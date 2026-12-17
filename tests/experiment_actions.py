"""Verifica cancelamento por fase e operações exploratórias no laboratório real."""
import json
import sys

from experiment_pilot import await_value, call, command, out, root, spec, state, submit, terminal


def cancel_at(label, stage):
    run = submit(spec(label))
    started = await_value(lambda: state(run), lambda row: row["state"] == stage)
    assert command({"op": "cancel", "run_id": run})["status"] == "accepted"
    snap = terminal(run)
    assert snap["state"] == "cancelled" and snap["cache_restored"], snap
    assert snap["active_engine"] is None
    (out / f"cancel-{stage}.json").write_text(json.dumps({"before": started, "after": snap}, indent=2)+"\n")
    return snap


def explore():
    run = submit(spec("exploratory"))
    ready = await_value(lambda: state(run), lambda row: (row.get("live") or {}).get("status") == "running")
    await_value(lambda: state(run), lambda row: (row.get("live") or {}).get("delivery"))
    mutate = lambda op, group, **extra: command({"op":op, "run_id":run, "group":group, **extra})
    assert mutate("resize", "fixo", count=3)["status"] == "accepted"
    too_many = mutate("resize", "fixo", count=6)
    assert too_many["status"] == "rejected", too_many
    assert mutate("resize", "fixo", count=1)["status"] == "accepted"
    addition = {**spec("exploratory")["load"]["groups"][0], "id": "extra", "clients": 1,
                "destination": "edge-02", "arrival": "gradual", "spread_s": 1}
    assert mutate("add", "extra", payload=addition)["status"] == "accepted"
    assert mutate("stop", "extra")["status"] == "accepted"
    assert command({"op":"cancel", "run_id":run})["status"] == "accepted"
    end = terminal(run)
    assert end["state"] == "cancelled" and end["cache_restored"] and end["active_engine"] is None, end
    manifest = json.loads(root
                          .joinpath("public","runs",run,"r1","manifest.json").read_text())
    assert manifest["active_at_close"] == 0
    (out/"explore.json").write_text(json.dumps({"before":ready,"after":end,"manifest":manifest}, indent=2)+"\n")
    print("Exploração: inclusão, crescimento, redução, recusa de excesso, fim de grupo e cancelamento.", flush=True)


if __name__ == "__main__":
    print("Preparação:",cancel_at("C","preparing")["state"], flush=True)
    print("Aquecimento:",cancel_at("D","warming")["state"], flush=True)
    explore()
