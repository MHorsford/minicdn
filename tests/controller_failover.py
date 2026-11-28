"""Demonstra a troca do consumidor Python durante GETs reais."""
import json
import subprocess

from controller_lab import COMMAND, OUT, api, close, compose, dump, open_session, until

RUN = "controller-data-failover"


def main():
    until(lambda snap: all(edge["delivery"]["state"] == "up" for edge in snap["edges"]))
    blocker = open_session("manual", target="edge-02")
    task = subprocess.Popen(
        COMMAND + ["exec", "-T", "generator", "python", "-m", "loadgen", "run",
                   "scenarios/controller-failover.json", "--run-id", RUN],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        first = until(lambda data: any(row["run_id"] == RUN for row in data["decisions"]) and
                      (data["edges"][0]["media"] or {}).get("n", 0) >= 2)
        assigned = next(row for row in first["decisions"] if row["run_id"] == RUN)
        assert assigned["edge_id"] == "edge-01", assigned
        dump("before-data-failover", first)
        compose("stop", "-t", "2", "edge1")
        stdout, stderr = task.communicate(timeout=38)
        (OUT / "failover-generator.txt").write_text(stdout + stderr)
        assert task.returncode == 0, stderr
        journal = compose("exec", "-T", "generator", "cat", f"/results/{RUN}/requests.jsonl").stdout
        events = json.loads(compose("exec", "-T", "generator", "cat", f"/results/{RUN}/events.json").stdout)
        demand = [json.loads(line) for line in journal.splitlines()]
        demand = [row for row in demand if row["phase"] == "demand"]
        assert any(row["destination"] == "edge-01" and row["status"] == 200 for row in demand)
        assert any(row["destination"] == "edge-02" and row["status"] == 200 and row["route_retry"] == 1 for row in demand)
        assert len({row["session_id"] for row in demand}) == 1
        assert all(row["destination"] in ("edge-01", "edge-02") for row in demand)
        assert [row["edge_id"] for row in events if row["action"] == "route_reassigned"] == ["edge-02"]
        dump("data-failover-decisions", api()["decisions"])
        print("Gerador: mesma sessão com GET 200 no Edge 01, falha e GET 200 reiterado no Edge 02.")
    finally:
        if task.poll() is None:
            task.terminate()
            task.wait(timeout=8)
        close(blocker)


if __name__ == "__main__":
    main()
