#!/usr/bin/env python3
"""Optional presentation supervisor. Does not change Docker, cache or WAN policy."""
import argparse
import base64
import ctypes
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler

from gateway_config import https_host, public_host, nginx_config, public_config

SCRIPT = Path(__file__).resolve()
USER = "professor"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


HTTP = build_opener(ProxyHandler({}), NoRedirect())


def request(url, headers=None, timeout=5):
    with HTTP.open(Request(url, headers=headers or {}), timeout=timeout) as response:
        return json.load(response)



def direct_request(settings, url, headers=None, timeout=5):
    host = public_host(settings["url"], True)
    target = f"{host}:18443:127.0.0.1:{settings['gateway_port']}"
    cmd = [
        "curl", "--noproxy", "*", "-sS",
        "--max-time", str(timeout),
        "--connect-to", target,
        "-w", "\\n%{http_code}"
    ]
    for key, value in (headers or {}).items():
        cmd.extend(["-H", f"{key}: {value}"])
    result = subprocess.run(
        cmd + [url], capture_output=True, text=True
    )
    if result.returncode:
        raise OSError(result.stderr.strip())
    body, status = result.stdout.rsplit("\n", 1)
    if int(status) != 200:
        raise HTTPError(url, int(status), "HTTP", None, None)
    return json.loads(body)


def private_write(path, content):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(content)


def write_json(path, obj):
    private_write(path, json.dumps(obj, ensure_ascii=False))


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def proc_start(pid):
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
        tail = raw[raw.rfind(")") + 2:].split()
        return tail[19] if tail[0] != "Z" else None
    except (OSError, IndexError):
        return None


def own_process(state):
    if not isinstance(state, dict):
        return None
    pid = state.get("pid")
    if not isinstance(pid, int) or pid < 2 or not state.get("start") or proc_start(pid) != state["start"]:
        return None
    try:
        args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        if os.fsencode(SCRIPT) not in args or b"serve" not in args:
            return None
    except OSError:
        return None
    return pid


def stop(root):
    state = read_json(root / "supervisor.json")
    pid = own_process(state)
    if pid:
        os.kill(pid, signal.SIGTERM)
        for _ in range(100):
            if not own_process(state):
                break
            time.sleep(.1)
        else:
            raise RuntimeError("Gateway ainda encerrando; consulte public-access/supervisor.log.")
    for filename in ("supervisor.json", "ready.json", "settings.json", "htpasswd", "config.json", "nginx.conf", "normal-wan.enabled"):
        (root / filename).unlink(missing_ok=True)


def terminate(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


def parent_guard(parent):
    # Linux/WSL: do not leave a live tunnel if the supervisor is killed.
    if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM, 0, 0, 0) != 0 or os.getppid() != parent:
        os._exit(1)


def normal_wan(root):
    state = read_json(root.parent / "public" / "platform.json") or {}
    fresh = state.get("online") is True and isinstance(state.get("heartbeat"), (int, float)) and abs(time.time() - state["heartbeat"]) < 15
    normal = fresh and not state.get("wan_experiment") and not state.get("active")
    flag = root / "normal-wan.enabled"
    if normal:
        flag.touch(mode=0o600, exist_ok=True)
    else:
        flag.unlink(missing_ok=True)
    return normal


def serve(root):
    settings = read_json(root / "settings.json")
    if not settings:
        raise RuntimeError("Configuração pública ausente.")
    stop_requested = False

    def on_signal(*_):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    nginx = ngrok = None
    direct = bool(settings.get("direct"))

    def check(url, headers=None, timeout=5):
        if direct:
            return direct_request(settings, url, headers, timeout)
        return request(url, headers, timeout)
    parent = os.getpid()
    try:
        if not normal_wan(root):
            raise RuntimeError("Encerre a execução experimental antes de expor o Portal.")
        with (root / "nginx-process.log").open("a") as log:
            nginx = subprocess.Popen(["nginx", "-p", str(root) + "/", "-c", str(root / "nginx.conf"),
                                      "-g", "daemon off;"], stdout=log, stderr=log,
                                     preexec_fn=lambda: parent_guard(parent))
        auth = "Basic " + base64.b64encode(f"{USER}:{settings['password']}".encode()).decode()
        headers = {"Host": public_host(settings["url"], direct), "Authorization": auth}
        local_url = (
            settings["url"] + "/config.json" if direct else
            f"http://127.0.0.1:{settings['gateway_port']}/config.json"
        )
        for _ in range(30):
            if nginx.poll() is not None or stop_requested:
                raise RuntimeError("NGINX não iniciou.")
            try:
                if check(local_url, headers, timeout=3).get("public_access") is True:
                    break
            except (OSError, URLError, ValueError):
                time.sleep(.2)
        else:
            raise RuntimeError("Gateway local não confirmou a configuração.")
        if not direct:
            with (root / "ngrok.log").open("a") as log:
                ngrok = subprocess.Popen(["ngrok", "http", f"http://127.0.0.1:{settings['gateway_port']}",
                                          "--url", settings["url"], "--inspect=false", "--log=stdout"], stdout=log, stderr=log,
                                         preexec_fn=lambda: parent_guard(parent))
        remote = settings["url"] + "/config.json"
        probe = {"ngrok-skip-browser-warning": "1"}
        for _ in range(25):
            if stop_requested or (ngrok and ngrok.poll() is not None) or nginx.poll() is not None:
                raise RuntimeError("Túnel encerrou antes da validação HTTPS.")
            try:
                if settings["lab"]:
                    try:
                        check(remote, probe, timeout=3)
                    except HTTPError as error:
                        if error.code != 401:
                            raise
                    else:
                        raise RuntimeError("O laboratório exige autenticação.")
                    config = check(remote, {**probe, "Authorization": auth}, timeout=3)
                else:
                    config = check(remote, probe, timeout=3)
                if config.get("public_access") is True and config.get("catalog_origin") == settings["url"] + "/__public/catalog":
                    write_json(root / "ready.json", {"url": settings["url"]})
                    break
            except (OSError, URLError, ValueError):
                time.sleep(1)
        else:
            raise RuntimeError("Não foi possível validar a URL pública com autenticação.")
        while not stop_requested:
            normal = normal_wan(root)
            if not settings["lab"] and not normal:
                raise RuntimeError("Execução experimental iniciada ou Runner indisponível; acesso público encerrado.")
            if nginx.poll() is not None or (ngrok and ngrok.poll() is not None):
                raise RuntimeError("NGINX ou Ngrok encerrou; exposição desativada.")
            if proc_start(settings["runner_pid"]) != settings["runner_start"]:
                break
            time.sleep(.5)
    finally:
        (root / "ready.json").unlink(missing_ok=True)
        terminate(ngrok)
        terminate(nginx)
        for filename in ("settings.json", "htpasswd", "config.json", "nginx.conf", "normal-wan.enabled"):
            (root / filename).unlink(missing_ok=True)


def start(root, work, port, lab):
    if os.geteuid() == 0:
        raise RuntimeError("Execute como usuário WSL, sem sudo.")
    direct = os.environ.get("MINICDN_PUBLIC_DIRECT") == "1"
    binaries = ("nginx", "curl", "openssl") if direct else ("nginx", "ngrok", "openssl")
    for binary in binaries:
        if not shutil.which(binary):
            raise RuntimeError(f"Instale {binary} no WSL antes de usar --public.")
    state = read_json(root / "supervisor.json")
    if own_process(state):
        config = read_json(root / "settings.json")
        if not config or not read_json(root / "ready.json") or bool(config["lab"]) != lab or bool(config.get("direct")) != direct:
            raise RuntimeError("Modo público já iniciado ou em configuração. Use ./stop.sh antes de alterar permissões.")
        show(config)
        return
    stop(root)
    default_url = "https://minicdn.example.invalid:18443" if direct else ""
    url = os.environ.get("MINICDN_PUBLIC_URL", default_url).strip()
    if not url:
        if not sys.stdin.isatty():
            raise RuntimeError("Defina MINICDN_PUBLIC_URL com o domínio HTTPS atribuído pelo Ngrok.")
        url = input("URL HTTPS do seu domínio Ngrok (Dashboard > Domains): ").strip()
    public_host(url, direct)
    gateway_port = 18091 if direct else int(os.environ.get("MINICDN_PUBLIC_PORT", "18090"))
    tls = Path.home() / ".local/state/minicdn/tls" if direct else None
    if tls and not all((tls / name).is_file() for name in ("fullchain.pem", "privkey.pem")):
        raise RuntimeError("Certificado TLS local indisponivel.")
    if gateway_port in {port, 47080, 47081, 47089, 47181, 47182}:
        raise ValueError("Porta pública conflita com a plataforma.")
    runner_pid = int((work / "runner.pid").read_text())
    runner_start = proc_start(runner_pid)
    if not runner_start:
        raise RuntimeError("Runner local indisponível.")
    config = request(f"http://127.0.0.1:{port}/config.json")
    exposed = public_config(config, url, lab, direct)
    password = secrets.token_urlsafe(24)
    hashed = subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=password + "\n",
                            text=True, capture_output=True, check=True).stdout.strip()
    private_write(root / "htpasswd", f"{USER}:{hashed}\n")
    write_json(root / "config.json", exposed)
    write_json(root / "empty-runs.json", {"runs": []})
    private_write(root / "nginx.conf", nginx_config(config, url, port, gateway_port, lab, root, tls=tls))
    settings = dict(url=url, gateway_port=gateway_port, password=password, runner_pid=runner_pid,
                    runner_start=runner_start, lab=lab, direct=direct)
    write_json(root / "settings.json", settings)
    process = None
    try:
        subprocess.run(["nginx", "-t", "-p", str(root) + "/", "-c", str(root / "nginx.conf")], check=True)
        with (root / "supervisor.log").open("a") as log:
            process = subprocess.Popen([sys.executable, str(SCRIPT), "serve", str(work)],
                                       stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                       start_new_session=True)
        write_json(root / "supervisor.json", {"pid": process.pid, "start": proc_start(process.pid)})
        for _ in range(180):
            if process.poll() is not None:
                raise RuntimeError("Gateway encerrou durante a inicialização; consulte supervisor.log e ngrok.log.")
            if read_json(root / "ready.json"):
                show(settings)
                return
            time.sleep(.5)
        raise RuntimeError("A validação HTTPS não terminou; consulte os logs locais.")
    except BaseException:
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        stop(root)
        raise


def show(settings):
    print("Portal público:", settings["url"])
    print("Transporte:", "IPv6 direto + TLS" if settings.get("direct") else "Ngrok")
    if settings["lab"]:
        print("Usuário:", USER)
        print("Senha temporária:", settings["password"])
    print("Runner remoto:", "habilitado" if settings["lab"] else "somente leitura")
    print("Não compartilhe as credenciais fora da demonstração.")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("op", choices=("start", "stop", "serve"))
    parser.add_argument("work", type=Path)
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--lab", action="store_true")
    args = parser.parse_args()
    work = args.work.resolve()
    root = work / "public-access"
    if args.op == "stop" and not root.exists():
        return
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    if args.op == "serve":
        serve(root)
    elif args.op == "stop":
        stop(root)
    else:
        try:
            start(root, work, args.port, args.lab)
        except BaseException:
            if not own_process(read_json(root / "supervisor.json")):
                stop(root)
            raise


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"MiniCDN público: {error}", file=sys.stderr)
        sys.exit(1)
