"""Ensaio WAN serial. Um Origin HTTPS explícito, uma publicação autorizada e até três pares de segmentos."""
import argparse
from contextlib import closing
from hashlib import sha256
import http.client
import json
from pathlib import Path
from urllib.parse import urlsplit
import re
import signal
import ssl
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]
NGINX = "nginx:1.30.8-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3"
PYTHON = "python:3.13.11-slim-trixie@sha256:2b9c9803c6a287cafa0a8c917211dddd23dcd2016f049690ee5219f5d3f1636e"
NET = "minicdn-controller-ingress"
PLAYER = "http://127.0.0.1:8090"
MIB = 1024**2
MAX_BYTES = 120 * MIB
MAX_REQUESTS = 48
MAX_SECONDS = 720
OLD = "fd4bf46c3cadc4c3385d8676046a9339f35384c3"
BASE = re.compile(r"/videos/[a-f0-9]{32}/[a-f0-9]{32}(?:/(?:360p|480p|720p))?")
OBJECT = re.compile(r"segment[0-9]{5}\.ts")


def docker(*args, check=True):
    return subprocess.run(("docker", "--host", "unix:///var/run/docker.sock", *args),
                          cwd=ROOT, text=True, capture_output=True, timeout=18, check=check).stdout.strip()


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def jsonlines(path):
    if not path.exists():
        return []
    rows = []
    for line in path.read_text().splitlines():
        if line.startswith("{"):
            rows.append(json.loads(line))
    return rows


def deadline_exit(_signal, _frame):
    raise KeyboardInterrupt


class Edge:
    def __init__(self, prefix, name, upstream, work, cache, legacy=False):
        self.name = prefix + "-" + name
        self.observer = self.name + "-tcp"
        self.label = name
        self.work = work
        self.started = []
        files = work / "legacy" if legacy else ROOT / "edges"
        try:
            self.launch(upstream, files, cache)
        except BaseException:
            self.stop()
            raise

    def launch(self, upstream, files, cache):
        opts = {"EDGE_UPSTREAM":upstream,"EDGE_PLAYER_ORIGIN":PLAYER,"EDGE_CACHE_MODE":cache,
                "EDGE_BROWSER_CACHE":"no-store","EDGE_CACHE_SIZE":"128m","EDGE_CACHE_INACTIVE":"30m",
                "EDGE_CACHE_LOCK":"on","EDGE_CACHE_STALE":"strict","EDGE_ID":"edge-01",
                "NGINX_ENVSUBST_FILTER":"^EDGE_"}
        env = [arg for key,value in opts.items() for arg in ("-e",f"{key}={value}")]
        self.started.append(self.name)
        docker("run","-d","--name",self.name,"--network",NET,"--pull","never","--pids-limit","24",
               "--security-opt","no-new-privileges","--memory","128m","--cpus",".5",
               "-p","127.0.0.1::80",*env,
               "-v",f'{self.work/"nginx.conf"}:/etc/nginx/nginx.conf:ro',
               "-v",f'{files/"nginx.conf.template"}:/etc/nginx/templates/default.conf.template:ro',
               "-v",f'{files/"15-edge.envsh"}:/docker-entrypoint.d/15-edge.envsh:ro',
               "-v",f"{self.name}-cache:/var/cache/nginx",NGINX)
        self.port=int(docker("port",self.name,"80/tcp").rsplit(":",1)[1])
        self.started.append(self.observer)
        docker("run","-d","--name",self.observer,"--network",f"container:{self.name}","--pull","never",
               "--cap-drop","ALL","--cap-add","NET_RAW","--read-only","--memory","64m","--cpus",".2","--pids-limit","12",
               "-v",f'{ROOT/"scripts/wan/tcp_observer.py"}:/observer.py:ro',PYTHON,"python","-u","/observer.py")
        end=time.monotonic()+14
        while time.monotonic()<end:
            log=docker("logs",self.observer,check=False)
            if '"ready": true' in log:
                try:
                    self.configuration()
                    return
                except subprocess.CalledProcessError:
                    pass
            time.sleep(.25)
        raise RuntimeError("Edge ou observador TCP não ficou pronto.")

    def configuration(self):
        conf=docker("exec",self.name,"nginx","-T")
        (self.work/(self.label+"-effective.txt")).write_text(conf+"\n")
        if "proxy_ssl_verify on;" not in conf:
            raise RuntimeError("Verificação de certificados desativada.")

    def connection(self):
        return http.client.HTTPConnection("127.0.0.1",self.port,timeout=4)

    def reset(self):
        docker("exec",self.name,"nginx","-s","reload")
        # Espera fechar sockets HTTPS upstream ativos ou ociosos no namespace.
        end=time.monotonic()+8
        while time.monotonic()<end:
            table=docker("exec",self.name,"cat","/proc/net/tcp")
            if not any(row.split()[2].endswith(":01BB") and row.split()[3] in {"01","02","03","08"}
                       for row in table.splitlines()[1:]):
                return
            time.sleep(.25)
        raise RuntimeError("O pool anterior ainda tem conexão com o Origin.")

    def sockets(self):
        table=docker("exec",self.name,"cat","/proc/net/tcp")
        return [sha256((" ".join(row.split()[1:3])+":"+row.split()[9]).encode()).hexdigest()[:16]
                for row in table.splitlines()[1:]
                if row.split()[2].endswith(":01BB") and row.split()[3]=="01"]

    def stop(self):
        failures=[]
        for name in reversed(self.started):
            tag="tcp" if name==self.observer else "edge"
            try:
                docker("stop","-t","2",name,check=False)
                (self.work/(self.label+"-"+tag+".jsonl")).write_text(docker("logs",name,check=False)+"\n")
                if docker("inspect","--format","{{.State.Running}}",name,check=False)=="true":
                    failures.append(name)
            except subprocess.SubprocessError:
                failures.append(name)
        if failures:
            raise RuntimeError("Parada não confirmada: "+", ".join(failures))


class Campaign:
    def __init__(self, work, upstream, manifest, prior):
        self.work = work
        self.origin = urlsplit(upstream).hostname
        if not self.origin or upstream != "https://" + self.origin:
            raise ValueError("Configure somente a origem HTTPS completa e autorizada.")
        self.manifest = manifest
        if not manifest.endswith("/index.m3u8") or not BASE.fullmatch(manifest.removesuffix("/index.m3u8")):
            raise ValueError("Manifesto VOD canônico autorizado é obrigatório.")
        self.rows=[]
        previous=jsonlines(prior/"requests.jsonl") if prior else []
        self.prior_count=previous[-1]["sequence"] if previous else 0
        self.cost=previous[-1]["bytes_accounted_total"] if previous else 0
        previous_control=json.loads((prior/"control.json").read_text()) if previous else {}
        self.deadline_ns=(previous_control.get("deadline_unix_ns") or
                          previous[0]["utc_start_ns"]+MAX_SECONDS*10**9) if previous else None
        self.start=None
        self.last=None
        self.errors=0
        self.context=ssl.create_default_context()
        self.context.set_alpn_protocols(["http/1.1"])

    def direct(self):
        return http.client.HTTPSConnection(self.origin,timeout=4,context=self.context)

    def fetch(self, conn, label, method, path, *, limit, upstream_bound=0, expected=(200,), headers=None):
        if self.start is None:
            self.start=time.monotonic()
            if self.deadline_ns is None:
                self.deadline_ns=time.time_ns()+MAX_SECONDS*10**9
        if self.last is not None:
            time.sleep(max(0,2.05-(time.monotonic()-self.last)))
        if self.prior_count+len(self.rows)>=MAX_REQUESTS or time.time_ns()+4_000_000_000>self.deadline_ns:
            raise RuntimeError("Prazo ou teto global de requisições atingido.")
        allowance=0 if method=="HEAD" else limit
        if self.cost+allowance+upstream_bound>MAX_BYTES:
            raise RuntimeError("Reserva de bytes ultrapassaria o teto.")
        start=time.monotonic()
        row=dict(sequence=self.prior_count+len(self.rows)+1,label=label,method=method,path=path,utc_start_ns=time.time_ns(),
                 admitted_bytes=allowance+upstream_bound, status=None, bytes=0)
        self.rows.append(row)
        signal.setitimer(signal.ITIMER_REAL,4)
        collected=bytearray()
        checksum=sha256()
        try:
            conn.request(method,path,headers={"Origin":PLAYER,**(headers or {})})
            resp=conn.getresponse()
            row["status"]=resp.status
            row["headers_ms"]=(time.monotonic()-start)*1000
            row["headers"]={k.lower():v for k,v in resp.getheaders() if k.lower() in {
                "content-length","cache-control","vary","x-cache-status","x-request-id","x-edge-id",
                "access-control-allow-origin","access-control-expose-headers","timing-allow-origin",
                "etag","last-modified","x-minicdn-browser-cache","content-type","server"}}
            row["protocol"]={10:"HTTP/1.0",11:"HTTP/1.1"}.get(resp.version,str(resp.version))
            if isinstance(conn.sock,ssl.SSLSocket):
                row["tls"],row["alpn"]=conn.sock.version(),conn.sock.selected_alpn_protocol()
                row["tls_session_reused"]=conn.sock.session_reused
            size=row["headers"].get("content-length")
            if method!="HEAD" and size is not None and int(size)>limit:
                raise RuntimeError("Content-Length acima do limite admitido.")
            first=None
            if method=="HEAD":
                resp.read()
            while method!="HEAD":
                data=resp.read1(min(16384,max(1,limit-row["bytes"]+1)))
                if not data:
                    break
                if first is None:
                    first=time.monotonic()
                row["bytes"]+=len(data)
                if row["bytes"]>limit:
                    raise RuntimeError("Corpo ultrapassou o limite admitido.")
                checksum.update(data)
                if not path.endswith(".ts"):
                    collected.extend(data)
            resp.close()
            if method!="HEAD" and size is not None and row["bytes"]!=int(size):
                raise EOFError("Corpo terminou antes do Content-Length.")
            end=time.monotonic()
            row.update(total_ms=(end-start)*1000,first_byte_ms=None if first is None else (first-start)*1000,
                       body_ms=None if first is None else (end-first)*1000,
                       sha256=checksum.hexdigest() if method!="HEAD" else None)
            row["goodput_mbps"]=8*row["bytes"]/row["body_ms"]/1000 if row["body_ms"] else None
            if resp.status==429 or resp.status>=500:
                raise RuntimeError("Origin/Edge indisponível ou em proteção HTTP.")
            if resp.status not in expected:
                self.errors+=1
                row["error"]="http-unexpected"
                if self.errors>=2:
                    raise RuntimeError("Dois códigos HTTP consecutivos fora do esperado.")
                return row,bytes(collected)
            self.errors=0
            return row,bytes(collected)
        except BaseException as error:
            row["error"]=type(error).__name__
            conn.close()
            raise
        finally:
            signal.setitimer(signal.ITIMER_REAL,0)
            self.last=time.monotonic()
            row["utc_end_ns"]=time.time_ns()
            # Reserva conservadora upstream para B/C e zero para HIT observado.
            upper=0 if row.get("headers",{}).get("x-cache-status")=="HIT" and row.get("status")==200 else upstream_bound
            self.cost+=row["bytes"]+upper
            row["bytes_accounted_total"]=self.cost
            with (self.work/"requests.jsonl").open("a") as file:
                file.write(json.dumps(row,ensure_ascii=False)+"\n")

    def metadata(self):
        with closing(self.direct()) as client:
            status,_=self.fetch(client,"preflight-health","GET","/healthz",limit=1024)
            catalog,body=self.fetch(client,"preflight-catalog","GET","/api/v1/catalog?limit=20",limit=131072)
            entries=json.loads(body)["items"]
            parts=self.manifest.split("/")
            publication=next((row for row in entries if row["id"]==parts[2]),None)
            published_path = publication.get("manifest_path") if publication else None
            expected_paths = {self.manifest, "/".join(parts[:4])+"/master.m3u8"} if len(parts)==6 else {self.manifest}
            if status["status"]!=200 or catalog["status"]!=200 or published_path not in expected_paths:
                raise RuntimeError("Publicação autorizada ausente na página consultada.")
            self.fetch(client,"preflight-manifest-head","HEAD",self.manifest,limit=0)
            row,manifest=self.fetch(client,"preflight-manifest","GET",self.manifest,limit=131072)
            if row["status"]!=200 or row["headers"].get("access-control-allow-origin")!=PLAYER:
                raise RuntimeError("Manifesto ou CORS fora do contrato.")
            lines=manifest.decode().splitlines()
            if not lines or lines[0]!="#EXTM3U" or "#EXT-X-ENDLIST" not in lines:
                raise ValueError("Playlist de mídia VOD obrigatória.")
            names=[line for line in lines if line and not line.startswith("#")]
            if not names or not all(OBJECT.fullmatch(name) for name in names):
                raise ValueError("Segmentos fora do contrato.")
            prefix=self.manifest.rsplit("/",1)[0]+"/"
            return publication,[prefix+name for name in names]

    def lane(self, client, label, paths, states, sizes, proxy=False):
        output=[]
        for path,state in zip(paths,states):
            limit=sizes[path]
            row,_=self.fetch(client,label,"GET",path,limit=limit,
                             upstream_bound=limit if proxy else 0)
            if row["status"]!=200 or row["bytes"]!=limit or row["headers"].get("x-cache-status")!=state:
                raise RuntimeError("Estado HTTP/cache divergiu do protocolo.")
            output.append(row)
        return output

    def measure(self, edges):
        publication,paths=self.metadata()
        selected=paths[:min(6,len(paths)//2*2)]
        if len(selected)<2:
            raise RuntimeError("A publicação precisa de pelo menos dois segmentos próprios.")
        with closing(self.direct()) as client:
            sizes={}
            for path in selected:
                info,_=self.fetch(client,"preflight-segment-head","HEAD",path,limit=0)
                length=int(info.get("headers",{}).get("content-length","0"))
                if info["status"]!=200 or not 0 < length <= 8*MIB:
                    raise RuntimeError("Tamanho de segmento fora do orçamento.")
                sizes[path]=length
            smoke=self.lane(client,"smoke-A",selected[:1],[None],sizes)
        with closing(edges["B"].connection()) as client:
            proxied=self.lane(client,"smoke-B",selected[:1],["DISABLED"],sizes,True)
        edges["B"].reset()
        if proxied[0]["sha256"]!=smoke[0]["sha256"]:
            raise RuntimeError("SHA-256 divergiu no smoke.")
        # A, B atual, B legado, C e D usam os mesmos dois segmentos por bloco.
        # Reserva de D conta potencial upstream até confirmar HIT. Nunca usa o cache definitivo.
        order=[["A","B","B-legacy","C","D"],["B-legacy","B","A","C","D"],["C","D","A","B-legacy","B"]]
        completed=0
        for i in range(len(selected)//2):
            pair=selected[2*i:2*i+2]
            if self.cost+12*sum(sizes[path] for path in pair)>MAX_BYTES:
                break
            cases={}
            for case in order[i]:
                if case=="A":
                    with closing(self.direct()) as client:
                        cases[case]=self.lane(client,f"{i+1}-{case}",pair,[None,None],sizes)
                else:
                    edge=edges["C"] if case=="D" else edges[case]
                    cache={"B":"DISABLED","B-legacy":"DISABLED","C":"MISS","D":"HIT"}[case]
                    with closing(edge.connection()) as client:
                        cases[case]=self.lane(client,f"{i+1}-{case}",pair,[cache,cache],sizes,True)
                    edge.reset()
            assert all([row["sha256"] for row in group]==[row["sha256"] for row in cases["A"]]
                       for group in cases.values()), "Divergência de SHA-256 entre caminhos."
            completed+=1
            write(self.work/"design.json",{"blocks_completed":completed,"condition_order":order[:completed],
                       "publication":{key:publication.get(key) for key in ("id","stream_type","qualities","segment_seconds")},
                       "selected_sizes":sizes,"request_budget":MAX_REQUESTS,"byte_budget":MAX_BYTES,
                       "seconds_budget":MAX_SECONDS})
        if not completed:
            raise RuntimeError("Nenhum bloco coube na reserva.")
        last=selected[2*completed-1]
        with closing(edges["C"].connection()) as client:
            row,_=self.fetch(client,"experimental-edge-header","GET",last,limit=sizes[last],
                              upstream_bound=sizes[last],headers={"Accept":"application/vnd.minicdn.browser-experimental",
                              "Cache-Control":"no-cache","Pragma":"no-cache"})
            if (row["status"]!=200 or row["headers"].get("x-cache-status")!="HIT" or
                row["headers"].get("x-minicdn-browser-cache")!="experimental-v1" or
                row["headers"].get("cache-control")!="no-store"):
                raise RuntimeError("Perfil downstream não confirmado no smoke HTTP com upstream remoto.")
        edges["C"].reset()


    def connection_check(self, edges, prior):
        if prior is None:
            raise ValueError("A confirmação usa objetos pareados já medidos.")
        previous=jsonlines(prior/"requests.jsonl")
        originals=[row for row in previous if row["label"]=="1-A" and row["status"]==200]
        if len(originals)!=2:
            raise ValueError("Dois objetos previamente autorizados são obrigatórios.")
        observations=[]
        for case,state in (("B","DISABLED"),("B-legacy","DISABLED"),("C","MISS")):
            edge=edges[case]
            if edge.sockets():
                raise RuntimeError("Pool de confirmação já estava aberto.")
            with closing(edge.connection()) as client:
                for old in originals:
                    path=old["path"]
                    size=old["bytes"]
                    row=self.lane(client,f"1-{case}",[path],[state],{path:size},True)[0]
                    if row["sha256"]!=old["sha256"]:
                        raise RuntimeError("Objeto original mudou antes da confirmação.")
                    observations.append({"case":case,"sequence":row["sequence"],"socket_ids":edge.sockets()})
                    write(self.work/"socket-observations.json",observations)
            edge.reset()


def on_request_timeout(_signal,_frame):
    raise TimeoutError("Quatro segundos por tentativa.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("manifest")
    parser.add_argument("output",type=Path)
    parser.add_argument("--prior",type=Path,help="Tentativa interrompida do mesmo orçamento WAN.")
    parser.add_argument("--connection-check-only",action="store_true",help="Até seis GETs para confirmar o pool.")
    args=parser.parse_args()
    work=args.output.resolve()
    work.mkdir()
    prefix="minicdn-wan-"+work.parent.name.rsplit(".",1)[-1].lower()
    if not re.fullmatch("minicdn-wan-[a-z0-9]{8}",prefix):
        raise ValueError("Use um diretório temporário exclusivo via mktemp.")
    if args.prior:
        prefix += "-tcp-proof" if args.connection_check_only else "-continued"
    (work/"nginx.conf").write_text(
        "user nginx; worker_processes 1; error_log /dev/stderr warn;\n"
        "events { worker_connections 128; }\n"
        "http { include /etc/nginx/mime.types; include /etc/nginx/conf.d/*.conf; }\n")
    (work/"legacy").mkdir()
    for name in ("nginx.conf.template","15-edge.envsh"):
        data=subprocess.check_output(("git","show",f"{OLD}:edges/{name}"),cwd=ROOT,timeout=8)
        dst=work/"legacy"/name
        dst.write_bytes(data)
        dst.chmod(0o755 if dst.suffix==".envsh" else 0o644)
    net=lambda:docker("network","inspect",NET,"--format","{{.Driver}} {{.Internal}} {{len .Containers}}")
    inventory=lambda:{"network":net(),"active":docker("ps","--format","{{.Names}} {{.Status}}")}
    write(work/"inventory-before.json",inventory())
    if net()!="bridge false 0":
        raise RuntimeError("Rede de ensaio com endpoints ou configuração inesperada.")
    for signum in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        signal.signal(signum,deadline_exit)
    signal.signal(signal.SIGALRM,on_request_timeout)
    edges={}
    campaign=Campaign(work,args.origin,args.manifest,args.prior)
    try:
        for tag,cache,legacy in (("B","disabled",False),("B-legacy","disabled",True),("C","enabled",False)):
            edges[tag]=Edge(prefix,tag.lower(),args.origin,work,cache,legacy)
        # Valida a topologia antes da primeira requisição à VPS.
        if net()!="bridge false 3":
            raise RuntimeError("Topologia de rede efetiva fora do desenho.")
        if args.connection_check_only:
            campaign.connection_check(edges,args.prior)
        else:
            campaign.measure(edges)
    finally:
        errors=[]
        for edge in edges.values():
            try:
                edge.stop()
            except RuntimeError as error:
                errors.append(str(error))
        write(work/"inventory-after.json",inventory())
        write(work/"control.json",{"requests":campaign.prior_count+len(campaign.rows),"attempt_requests":len(campaign.rows),
              "conservative_bytes":campaign.cost, "deadline_unix_ns":campaign.deadline_ns,
              "seconds":None if campaign.start is None else time.monotonic()-campaign.start,"stop_errors":errors})
        if errors:
            raise RuntimeError(" ".join(errors))


if __name__=="__main__":
    main()
