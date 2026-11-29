"""Sonda sequencial HTTPS local. Execute no serviço probe da composição dedicada."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection
import json
from pathlib import Path
import ssl
from time import perf_counter, sleep

ROOT = Path("/fixture/public")
TLS = ssl.create_default_context(cafile="/fixture/ca.crt")
TLS.set_alpn_protocols(["http/1.1"])
CORS = "http://127.0.0.1:8090"
BROWSER_PROFILE = {"Accept": "application/vnd.minicdn.browser-experimental",
                   "Cache-Control": "no-cache", "Pragma": "no-cache"}


def fetch(connection, target, path, **headers):
    start = perf_counter()
    connection.request("GET", path, headers={"Origin": CORS, **headers})
    response = connection.getresponse()
    header = perf_counter()
    body = response.read()
    end = perf_counter()
    return dict(target=target, path=path, status=response.status,
                request_id=response.getheader("X-Request-ID"), cache=response.getheader("X-Cache-Status"),
                cors=response.getheader("Access-Control-Allow-Origin"),
                browser_policy=response.getheader("X-MiniCDN-Browser-Cache"),
                cache_control=response.getheader("Cache-Control"), etag=response.getheader("ETag"),
                bytes=len(body), sha256=sha256(body).hexdigest(),
                header_ms=(header-start)*1000, body_ms=(end-header)*1000, total_ms=(end-start)*1000)


def main():
    files = sorted(path for path in ROOT.rglob("*.ts") if path.parent.name != "360p")
    objects = {"/" + path.relative_to(ROOT).as_posix(): sha256(path.read_bytes()).hexdigest() for path in files}
    first = next(iter(objects))
    with closing(HTTPSConnection("origin", timeout=3)) as untrusted:
        try:
            fetch(untrusted, "origin", first)
        except ssl.SSLCertVerificationError:
            pass
        else:
            raise AssertionError("Certificado local aceito sem CA.")
    rows = []
    for target in ("origin", "base-off", "new-off", "base-on", "new-on"):
        connection = HTTPSConnection("origin", context=TLS, timeout=3) if target == "origin" else HTTPConnection(target, timeout=3)
        phases = ("A",) if target == "origin" else ("B",) if target.endswith("-off") else ("C", "D")
        with closing(connection):
            for phase in phases:
                for path, expected in objects.items():
                    row = fetch(connection, target, path)
                    assert row["status"] == 200 and row["sha256"] == expected, row
                    assert row["cache"] == {"A": None, "B": "DISABLED", "C": "MISS", "D": "HIT"}[phase], row
                    assert row["cors"] == CORS and row["request_id"], row
                    if phase != "A":
                        assert row["cache_control"] == "no-store", row
                    rows.append(dict(phase=phase, **row))
    with closing(HTTPConnection("new-on", timeout=3)) as connection:
        partial = fetch(connection, "new-on", first, Range="bytes=0-187", **BROWSER_PROFILE)
        assert partial["status"] == 206 and partial["bytes"] == 188 and partial["cache"] == "BYPASS", partial
        assert partial["sha256"] == sha256((ROOT / first.lstrip("/")).read_bytes()[:188]).hexdigest()
        invalid_mode = fetch(connection, "new-on", first, Accept=BROWSER_PROFILE["Accept"])
        assert invalid_mode["status"] == 400, invalid_mode
        unmarked = fetch(connection, "new-on", first, **{"Cache-Control": "no-cache"})
        assert unmarked["cache"] == "BYPASS" and not unmarked["browser_policy"], unmarked
        query = fetch(connection, "new-on", first + "?variant=invalid")
        assert query["status"] == 400, query
        fresh = next(path for path in ROOT.rglob("*.ts") if path.parent.name == "360p")
        lock_path = "/" + fresh.relative_to(ROOT).as_posix()

        def parallel_fetch(_):
            with closing(HTTPConnection("new-on", timeout=3)) as client:
                row = fetch(client, "new-on", lock_path)
                assert row["status"] == 200 and row["sha256"] == sha256(fresh.read_bytes()).hexdigest(), row
                return row

        with ThreadPoolExecutor(max_workers=4) as pool:
            lock = list(pool.map(parallel_fetch, range(4)))
        assert sorted(row["cache"] for row in lock) == ["HIT", "HIT", "HIT", "MISS"], lock
        sleep(6)
        revalidated = fetch(connection, "new-on", first, **BROWSER_PROFILE)
        assert revalidated["status"] == 200 and revalidated["cache"] == "REVALIDATED", revalidated
        assert revalidated["sha256"] == objects[first], revalidated
        assert revalidated["browser_policy"] == "experimental-v1" and revalidated["cache_control"] == "no-store"
    print(json.dumps({"rows": rows, "guards": {"range": partial, "query": query, "lock": lock,
                      "invalid_mode": invalid_mode, "unmarked_no_cache": unmarked,
                      "revalidated": revalidated, "direct_rejects_untrusted_ca": True}}, indent=2))


if __name__ == "__main__":
    main()
