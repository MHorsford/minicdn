"""Ponte stdio iniciada somente pelo operador, com operações fixas da API existente."""
import json
import re
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
METHODS = {"start": "POST", "status": "GET", "cancel": "DELETE",
           "add": "PUT", "resize": "PATCH", "stop": "DELETE", "health": "GET"}


def identifier(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError("Identificador fora do contrato.")
    return value


def call(data):
    op = data["op"]
    method = METHODS[op]
    if op == "health":
        path = "/healthz"
    elif op == "start":
        path = "/runs"
    else:
        path = "/runs/" + identifier(data["id"])
        if op in ("add", "resize", "stop"):
            path += "/groups/" + identifier(data["group"])
    body = json.dumps(data["payload"]).encode() if "payload" in data else None
    request = Request("http://127.0.0.1:8110" + path, method=method, data=body,
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=6) as response:
            return {"status": response.status, "result": json.load(response)}
    except HTTPError as error:
        return {"status": error.code, "detail": error.read(200).decode(errors="replace")}


def serve():
    for line in sys.stdin.buffer:
        try:
            if len(line) > 1024**2:
                raise ValueError("Mensagem excede 1 MiB.")
            value = call(json.loads(line))
        except (KeyError, ValueError, OSError) as exc:
            value = {"status": 502, "detail": str(exc)}
        print(json.dumps(value, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    serve()
