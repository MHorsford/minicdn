#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
public=$(realpath -- "${1:?Caminho public de um corpus sintético}")
out=$(realpath -m -- "${2:?Caminho novo para evidências}")
mode=${3:-compare}
[[ "$mode" == compare || "$mode" == dns ]]
test -d "$public/videos"
mkdir -- "$out"
work=$(mktemp -d /tmp/minicdn-edge-performance.XXXXXXXX)
export EDGE_PERF_FIXTURE="$work/fixture" EDGE_PERF_BASELINE="$work/baseline"
project="minicdn-edge-performance-${work##*.}"
project=${project,,}
network=minicdn-loadgen-044_lab
dc() { timeout -k 4s 115s docker --host unix:///var/run/docker.sock compose --parallel 1 --project-directory "$PWD" --env-file /dev/null -p "$project" -f tests/compose-edge-performance.yml "$@"; }
inventory() {
    date -Ins
    docker ps --format '{{.Names}} {{.Status}}'
    docker network inspect "$network" --format '{{.Name}} internal={{.Internal}} subnet={{range .IPAM.Config}}{{.Subnet}}{{end}} endpoints={{len .Containers}}'
}
started=no
cleanup() {
    result=$?
    trap - EXIT
    trap '' INT TERM HUP
    set +e
    if [[ "$started" == yes ]]; then
        dc stop -t 2 >> "$out/compose.txt" 2>&1 || result=1
    fi
    { echo FINAL; inventory; } >> "$out/inventory.txt"
    # A chave pertence exclusivamente à CA descartável do ensaio, em pasta mktemp.
    shred -u -- "$EDGE_PERF_FIXTURE/tls/origin.key" "$EDGE_PERF_FIXTURE/tls/ca.key" 2>/dev/null || true
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
{ echo INICIAL; inventory; } > "$out/inventory.txt"
[[ "$(docker network inspect "$network" --format '{{.Internal}} {{len .Containers}} {{range .IPAM.Config}}{{.Subnet}}{{end}}')" == 'true 0 10.229.44.0/28' ]]
mkdir -p "$EDGE_PERF_FIXTURE/tls" "$EDGE_PERF_BASELINE"
cp -a -- "$public" "$EDGE_PERF_FIXTURE/public"
chmod -R a+rX "$EDGE_PERF_FIXTURE/public"
tls="$EDGE_PERF_FIXTURE/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=MiniCDN-test-CA -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign -keyout "$tls/ca.key" -out "$tls/ca.crt" > "$out/tls.txt" 2>&1
openssl req -new -newkey rsa:2048 -nodes -subj /CN=origin -keyout "$tls/origin.key" -out "$tls/origin.csr" >> "$out/tls.txt" 2>&1
printf '%s\n' subjectAltName=DNS:origin extendedKeyUsage=serverAuth authorityKeyIdentifier=keyid,issuer keyUsage=critical,digitalSignature,keyEncipherment > "$tls/extensions"
openssl x509 -req -in "$tls/origin.csr" -CA "$tls/ca.crt" -CAkey "$tls/ca.key" -CAcreateserial -days 1 -extfile "$tls/extensions" -out "$tls/origin.crt" >> "$out/tls.txt" 2>&1
baseline=fd4bf46c3cadc4c3385d8676046a9339f35384c3
if ! git cat-file -e "$baseline^{commit}" 2>/dev/null; then
    baseline=b99760f810a29bb5e39a76e5b873633eba83c09a
fi
git show "$baseline:edges/nginx.conf.template" > "$EDGE_PERF_BASELINE/template"
git show "$baseline:edges/15-edge.envsh" > "$EDGE_PERF_BASELINE/entrypoint"
chmod +x "$EDGE_PERF_BASELINE/entrypoint"
started=yes
if [[ "$mode" == dns ]]; then
    dc up -d --pull never origin new-off probe > "$out/compose.txt" 2>&1
    [[ "$(docker network inspect "$network" --format '{{.Internal}} {{len .Containers}}')" == 'true 3' ]]
    origin=$(dc ps -q origin)
    [[ -n "$origin" && "$(docker inspect "$origin" --format '{{index .Config.Labels "com.docker.compose.project"}}')" == "$project" ]]
    get() {
        dc exec -T probe python - <<'PYTEST'
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
import json
file = next(Path("/fixture/public").rglob("*.ts"))
path = "/" + file.relative_to("/fixture/public").as_posix()
client = HTTPConnection("new-off", timeout=4)
try:
    client.request("GET", path)
    response = client.getresponse()
    digest = sha256(response.read()).hexdigest()
    assert response.status == 200 and digest == sha256(file.read_bytes()).hexdigest(), response.status
    print(json.dumps({"path": path, "sha256": digest, "request_id": response.getheader("X-Request-ID")}))
finally:
    client.close()
PYTEST
    }
    get > "$out/before.json"
    timeout -k 3s 18s docker network disconnect "$network" "$origin"
    timeout -k 3s 18s docker network connect --alias origin --ip 10.229.44.11 "$network" "$origin"
    sleep 32
    get > "$out/after.json"
    dc logs --no-log-prefix --no-color origin | python3 -c 'import json,sys
for line in sys.stdin:
    if line.startswith("{"):
        print(json.dumps(json.loads(line)))' > "$out/origin.jsonl"
    python3 - "$out" <<'PYTEST'
import json
from pathlib import Path
import sys
directory = Path(sys.argv[1])
logs = {row["via_edge"]: row for row in map(json.loads, (directory / "origin.jsonl").read_text().splitlines())}
samples = [json.loads((directory / f"{label}.json").read_text()) for label in ("before", "after")]
assert samples[0]["sha256"] == samples[1]["sha256"]
addresses = [logs[sample["request_id"]]["server_addr"] for sample in samples]
assert addresses == ["10.229.44.2", "10.229.44.11"], addresses
print("Atualização DNS confirmada pelo endereço do Origin e SHA-256.")
PYTEST
    exit 0
fi
dc up -d --pull never > "$out/compose.txt" 2>&1
[[ "$(docker network inspect "$network" --format '{{.Internal}} {{len .Containers}}')" == 'true 6' ]]
for container in origin base-off base-on new-off new-on; do
    dc exec -T "$container" nginx -t >> "$out/compose.txt" 2>&1
done
for container in base-off base-on new-off new-on; do
    echo "$container" >> "$out/topology.txt"
    dc exec -T "$container" grep -E 'set .*https://origin|server origin:443|proxy_ssl_verify on' /etc/nginx/conf.d/default.conf >> "$out/topology.txt"
done
docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}} {{.BlockIO}}' $(dc ps -q) > "$out/resources.txt"
result=0
dc exec -T probe python - < tests/edge_performance.py > "$out/requests.json" 2> "$out/probe.txt" || result=$?
for container in origin base-off base-on new-off new-on; do
    dc logs --no-log-prefix --no-color "$container" | python3 -c 'import json,sys
for line in sys.stdin:
    try:
        obj=json.loads(line)
    except ValueError:
        continue
    obj.pop("remote_addr",None)
    print(json.dumps(obj))' > "$out/$container.jsonl"
done
exit "$result"
