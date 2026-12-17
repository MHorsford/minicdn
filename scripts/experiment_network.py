"""Agenda de uma rodada. Só o executor do workspace manipula o backend NetEm."""
from collections import deque
from datetime import datetime, timedelta
import json
import queue
import subprocess
import threading
import time

from experiment_records import fingerprint, utc
from lab.contract import write_json
from lab.netem_profile import Profile



ERRORS = (OSError, RuntimeError, ValueError, TypeError, KeyError, subprocess.SubprocessError)


def stamp():
    return {"utc": utc(), "monotonic_s": time.monotonic()}


class NetworkRound:
    def __init__(self, backend, job, part):
        self.backend = backend
        self.job = job
        self.file = part / "network.json"
        self.plan = job.spec["network_plan"]
        self.limit = job.spec["load"]["global_limits"]["duration_s"]
        self.pending = deque(enumerate(self.plan))
        self.inbox = queue.Queue(maxsize=1)
        self.closed = threading.Event()
        self.wake = threading.Event()
        self.thread = None
        self.epoch = None
        self.current = None
        self.error = None
        self.applied = []
        self.events = []
        self.last_reset = None
        self.overridden = False
        self.interventions = 0
        self.truncated = False
        self.browser_ended = False
        self.restored = None

    def persist(self):
        effective = [{"slot": row["slot"], "profile": row["profile"]} for row in self.applied]
        # O hash do tratamento não usa IDs Docker ou ruído do agendamento.
        treatment = "baseline" if all(not Profile(row["profile"]).shaped for row in effective) else fingerprint(effective)
        write_json(self.file, {
            "schema_version": 1, "demand_epoch": self.epoch, "requested": self.plan,
            "requested_fingerprint": fingerprint(self.plan), "effective_treatment": treatment,
            "effective_fingerprint": fingerprint(self.events), "applied": self.applied,
            "baseline_verified": getattr(self, "baseline_verified", False), "events": self.events,
            "restored": self.restored, "error": self.error, "manual_override": self.overridden,
            "complete": (not self.error and not self.pending and not self.truncated
                         and (self.overridden or len(self.applied) == len(self.plan))
                         and not self.job.cancel.is_set() and self.restored is True),
        })

    def event(self, name, **details):
        observation = {"event": name, **stamp(), **details}
        self.events.append(observation)
        if name in ("applied", "restored"):
            rows = [{"id": f"{self.job.id}:{self.file.parent.name}:{i}", "type": "network_" + row["event"],
                      "utc": row.get("confirmed", row)["utc"], "profile": row.get("profile"),
                      "reason": row.get("reason")}
                    for i, row in enumerate(self.events) if row["event"] in ("applied", "restored")]
            self.job.update(network_events=rows)
        self.persist()
        self.job.log("network_" + name, **details)
        return observation

    def prepare(self):
        baseline = self.backend.verify()
        if baseline["profile"] is not None:
            raise RuntimeError("Há filas de uma execução anterior. Use serve --recover.")
        self.baseline_verified = True
        self.event("baseline", verified=True)
        if self.pending and self.pending[0][1]["offset_s"] == 0:
            slot, profile = self.pending.popleft()
            self.apply(slot, profile, "initial", stamp())

    def release(self):
        self.epoch = stamp()
        if self.current:
            self.current["expiry"] = self.epoch["monotonic_s"] + self.current["profile"]["duration_s"]
        self.event("demand_released", demand_epoch=self.epoch)
        self.thread = threading.Thread(target=self.run, name="minicdn-network-timeline")
        self.thread.start()

    def apply(self, slot, profile, source, requested, *, previous=None):
        started = stamp()
        owner = self.job.id + "-" + str(slot)
        self.job.update(network={"state": "applying", "desired": profile})
        self.event("apply_started", slot=slot, source=source, requested=requested, requested_profile=profile)
        if previous is None:
            self.current = {"owner": owner, "profile": profile, "slot": slot, "expiry": None}
            snapshot = self.backend.apply(Profile(profile), owner)
        else:
            try:
                snapshot = self.backend.change_rate(Profile(previous["profile"]), Profile(profile), previous["owner"], owner)
            except ERRORS:
                # A operação pode ter falhado antes ou depois de atualizar o journal.
                self.current = previous
                if self.backend.state.exists():
                    journal_owner = json.loads(self.backend.state.read_text())["owner"]
                    if journal_owner in {previous["owner"], owner}:
                        self.current["owner"] = journal_owner
                raise
        confirmed = stamp()
        expiry = confirmed["monotonic_s"] + profile["duration_s"]
        if source == "manual":
            # A confirmação pode consumir parte da janela disponível na admissão.
            expiry = min(expiry, self.epoch["monotonic_s"] + self.limit)
        self.current = {"owner": owner, "profile": profile, "slot": slot, "expiry": expiry}
        baseline_idle = None if previous or self.last_reset is None else started["monotonic_s"] - self.last_reset
        gap = None if previous or self.last_reset is None else confirmed["monotonic_s"] - self.last_reset
        details = {"slot": slot, "source": source, "profile": snapshot["profile"],
                   "requested": requested, "started": started, "confirmed": confirmed,
                   "administrative_s": confirmed["monotonic_s"] - started["monotonic_s"],
                   "dispatch_lag_s": started["monotonic_s"] - requested["monotonic_s"],
                   "verified_baseline_gap_s": baseline_idle, "gap_between_confirmations_s": gap,
                   "kernel": snapshot["interfaces"], "timings": snapshot.get("timings"),
                   "installation_method": "change-rate" if previous else "apply", "expires_monotonic_s": expiry,
                   "previous_kernel": snapshot.get("previous")}
        self.applied.append(details)
        self.event("applied", **details)
        self.job.update(network={"state": "verified", "applied": profile, "confirmed_utc": confirmed["utc"],
                                 "last_verification": "kernel", "slot": slot})

    def restore(self, reason):
        if self.current is None:
            return
        current = self.current
        started = stamp()
        if reason == "run-end" and current["expiry"] and started["monotonic_s"] + .12 < current["expiry"]:
            self.truncated = True
        self.job.update(network={"state": "restoring", "applied": current["profile"]})
        result = self.backend.reset(current["owner"])
        if not result["restored"]:
            raise RuntimeError("A propriedade do perfil mudou durante a rodada.")
        self.current = None
        stopped = self.event("restored", slot=current["slot"], reason=reason, started=started,
                             counters=result.get("previous", {}), timings=result.get("timings", {}))
        self.last_reset = stopped["monotonic_s"]
        drops = [q["drops"] for record in stopped["counters"].values()
                 for q in record["qdiscs"] if q["kind"] == "netem"]
        self.job.update(network_drops=(self.job.state.get("network_drops") or 0)+sum(drops) if drops
                        else self.job.state.get("network_drops"),
                        network={"state": "baseline", "last_verification": "restored",
                                 "confirmed_utc": stopped["utc"]})

    def enqueue(self, profile):
        if self.closed.is_set() or self.error or self.epoch is None:
            raise ValueError("Agenda indisponível.")
        remaining = self.limit - (time.monotonic() - self.epoch["monotonic_s"])
        if profile and profile["duration_s"] >= remaining:
            raise ValueError("O perfil não cabe na janela restante.")
        if self.interventions >= 8:
            raise ValueError("Limite de intervenções da rodada atingido.")
        try:
            self.inbox.put_nowait((profile, stamp()))
        except queue.Full as exc:
            raise ValueError("Já existe intervenção aguardando aplicação.") from exc
        self.interventions += 1
        self.wake.set()

    def rate_transition(self, now):
        if not self.pending or self.current is None:
            return False
        slot, upcoming = self.pending[0]
        before = self.current["profile"]
        adjustable = {"rate_mbps", "offset_s", "duration_s"}
        if (before["offset_s"] + before["duration_s"] != upcoming["offset_s"]
                or not before["rate_mbps"] or not upcoming["rate_mbps"]
                or any(before[key] != upcoming[key] for key in before.keys() - adjustable)):
            return False
        offset = upcoming["offset_s"]
        due = self.epoch["monotonic_s"] + offset
        if now < due:
            return False
        if now + upcoming["duration_s"] > self.epoch["monotonic_s"] + self.limit:
            return False
        self.pending.popleft()
        requested = {"monotonic_s": due,
                     "utc": (datetime.fromisoformat(self.epoch["utc"]) + timedelta(seconds=offset)).isoformat()}
        self.apply(slot, upcoming, "scheduled", requested, previous=self.current)
        return True

    def run_g2(self):
        # The initial queue is installed during prepare(). Keep it during startup.
        # Only the Runner's authenticated browser-playing event anchors subsequent rates.
        limit = self.epoch["monotonic_s"] + self.limit
        if not self.current or self.current["slot"] != 0:
            raise RuntimeError("G2 sem perfil inicial verificado.")
        self.current["expiry"] = limit
        while not self.closed.is_set() and not self.job.cancel.is_set():
            now = time.monotonic()
            if now >= limit:
                if self.pending:
                    raise TimeoutError("G2 não completou as transições antes do prazo.")
                return
            demand = getattr(self.job, "w2", None)
            anchor = getattr(demand, "playing", None)
            if anchor is not None and self.pending:
                slot, profile = self.pending[0]
                due = anchor + profile["offset_s"]
                if now >= due:
                    if now > due + 5 or now >= limit:
                        raise TimeoutError("G2 perdeu o instante programado de transição.")
                    self.pending.popleft()
                    requested = {"monotonic_s": due, "utc": (datetime.fromisoformat(self.epoch["utc"]) +
                        timedelta(seconds=due-self.epoch["monotonic_s"])).isoformat()}
                    # Same link, direction and qdisc; only the rate changes. No unshaped gap.
                    self.apply(slot, profile, "scheduled-playing", requested, previous=self.current)
                    self.current["expiry"] = limit
                    if self.applied[-1]["confirmed"]["monotonic_s"] > due + 5:
                        raise TimeoutError("G2: confirmação do kernel fora da tolerância de 5 s.")
            self.wake.wait(.05)
            self.wake.clear()

    def run(self):
        try:
            if (self.job.spec.get("w2"), self.job.spec["load"]["name"]) in {
                    ("G", "abr-dynamic-g2"), ("H", "abr-dynamic-h"), ("I", "abr-dynamic-i")}:
                self.run_g2()
                return
            while not self.closed.is_set() and not self.job.cancel.is_set():
                now = time.monotonic()
                try:
                    override = self.inbox.get_nowait()
                except queue.Empty:
                    override = None
                if override is not None:
                    profile, requested = override
                    self.overridden = True
                    self.event("manual", requested=requested, requested_profile=profile,
                               discarded_slots=[slot for slot, _ in self.pending])
                    self.pending.clear()
                    self.restore("manual")
                    if profile:
                        self.apply("manual-" + str(len(self.applied)), profile, "manual", requested)
                elif self.current and now >= self.current["expiry"]:
                    if not self.rate_transition(now):
                        self.restore("duration")
                elif not self.current and self.pending:
                    slot, profile = self.pending[0]
                    offset = profile["offset_s"]
                    due = self.epoch["monotonic_s"] + offset
                    if now >= due:
                        self.pending.popleft()
                        # O offset é o instante-alvo. A duração conta após a
                        # confirmação. Um slot atrasado só é recusado quando
                        # nem sua duração cabe na janela global da rodada.
                        if now + profile["duration_s"] > self.epoch["monotonic_s"] + self.limit:
                            self.event("missed", slot=slot, requested_profile=profile)
                            raise TimeoutError("A transição já não cabe na janela global da demanda.")
                        requested = {"utc": (datetime.fromisoformat(self.epoch["utc"]) +
                                              timedelta(seconds=offset)).isoformat(), "monotonic_s": due}
                        self.apply(slot, profile, "scheduled", requested)
                self.wake.wait(.05)
                self.wake.clear()
        except ERRORS as exc:
            self.error = str(exc)[:500]
            self.event("error", detail=self.error)
        finally:
            self.closed.set()
            self.cleanup()

    def cleanup(self):
        try:
            reason = "cancelled" if self.job.cancel.is_set() else "browser-ended" if self.browser_ended else "run-end"
            self.restore(reason)
            self.restored = not self.backend.state.exists()
            if not self.restored:
                raise RuntimeError("Journal NetEm ainda presente.")
        except ERRORS as exc:
            self.restored = False
            self.error = str(exc)[:500]
            self.event("restore_failed", detail=self.error)
        self.persist()

    def finish(self):
        self.closed.set()
        self.wake.set()
        if self.thread is None:
            self.cleanup()
        else:
            self.thread.join()
        if self.error:
            raise RuntimeError(self.error)
