"""Render a fixed, authenticated NGINX presentation gateway (no arbitrary upstreams)."""
import re
from pathlib import Path
from urllib.parse import urlsplit

MEDIA = r"/videos/[a-f0-9]{32}/[a-f0-9]{32}/(?:(?:(?:360p|480p|720p)/)?(?:index\.m3u8|segment[0-9]{5}\.ts)|master\.m3u8)"
HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+")


def https_host(value):
    parsed = urlsplit(value)
    if not parsed.hostname or not HOST.fullmatch(parsed.hostname) or value != "https://" + parsed.hostname:
        raise ValueError("Informe uma URL HTTPS com domínio, sem porta, caminho ou parâmetros.")
    return parsed.hostname



def public_host(value, direct=False):
    if not direct:
        return https_host(value)
    parsed = urlsplit(value)
    host = https_host("https://" + (parsed.hostname or ""))
    if value != f"https://{host}:18443":
        raise ValueError("Modo direto exige HTTPS na porta 18443.")
    return host


def public_config(config, url, lab, direct=False):
    public_host(url, direct)
    if config.get("environment") != "wan" or not config.get("controller") or not config.get("experiment"):
        raise ValueError("Modo público exige o Portal WAN integrado.")
    expected = {"edge-01": "http://127.0.0.1:47181", "edge-02": "http://127.0.0.1:47182"}
    sources = []
    for item in config["sources"]:
        key = item["id"]
        if key == "origin":
            https_host(item["url"])
            suffix = "origin"
        elif key in expected and item["url"] == expected[key]:
            suffix = {"edge-01": "edge1", "edge-02": "edge2"}[key]
        else:
            raise ValueError("Fonte fora da topologia WAN.")
        sources.append({**item, "controller_url": item["url"], "url": url + "/__public/" + suffix})
    if {item["id"] for item in sources} != {"origin", *expected} or len(sources) != 3:
        raise ValueError("Inventário de fontes inválido.")
    https_host(config["catalog_origin"])
    return {**config, "sources": sources, "catalog_origin": url + "/__public/catalog",
            "experiment_origin": url + "/__public/experiment-origin",
            "experiment_catalog": url + "/__public/experiment-catalog",
            "public_access": True, "public_lab": bool(lab),
            "public_demo": bool(direct and not lab),
            "public_origin_latency": bool(direct and not lab and any(
                item["id"] == "origin" and item["controller_url"] == "https://origin.example.invalid"
                for item in sources))}


def nginx_config(config, url, port, gateway_port, lab, root, ca="/etc/ssl/certs/ca-certificates.crt", tls=None):
    host = public_host(url, bool(tls))
    demo = bool(tls) and not lab
    origin = https_host(next(row["url"] for row in config["sources"] if row["id"] == "origin"))
    catalog = https_host(config["catalog_origin"])
    for number in (port, gateway_port):
        if not isinstance(number, int) or not 1024 <= number <= 65535:
            raise ValueError("Porta inválida.")
    if port != 8090:
        raise ValueError("O Controller integrado exige a porta 8090 neste modo.")
    # Avoid NGINX configuration injection from local filesystem paths.
    def q(path):
        value = str(path)
        if any(c in value for c in '\n\r"\\$'):
            raise ValueError("Caminho incompatível com NGINX.")
        return '"' + value + '"'
    portal = f"http://127.0.0.1:{port}"
    local = "http://127.0.0.1:8090"
    tls_lines = ""
    if tls:
        tls_lines = (
            f"ssl_certificate {q(tls / 'fullchain.pem')}; "
            f"ssl_certificate_key {q(tls / 'privkey.pem')}; "
            "ssl_protocols TLSv1.2 TLSv1.3;"
        )
    head = f"""
worker_processes 1;
pid {q(root / 'nginx.pid')};
error_log {q(root / 'nginx.log')} warn;
events {{ worker_connections 128; }}
http {{
    map_hash_bucket_size 128;
    access_log off;
    client_body_temp_path {q(root / 'client_body')};
    proxy_temp_path {q(root / 'proxy_temp')};
    fastcgi_temp_path {q(root / 'fastcgi_temp')};
    uwsgi_temp_path {q(root / 'uwsgi_temp')};
    scgi_temp_path {q(root / 'scgi_temp')};
    client_max_body_size 48k;
    client_body_timeout 10s;
    proxy_connect_timeout 3s;
    proxy_read_timeout 35s;
    proxy_send_timeout 15s;
    proxy_http_version 1.1;
    proxy_buffering off;
    proxy_cache off;
    proxy_redirect off;
    proxy_set_header Connection "";
    proxy_set_header Authorization "";
    proxy_set_header Cookie "";
    proxy_set_header X-Forwarded-For "";
    proxy_set_header X-Forwarded-Host "";
    proxy_set_header X-Forwarded-Proto "";
    proxy_set_header Origin "{local}";
    proxy_ssl_server_name on;
    proxy_ssl_verify on;
    proxy_ssl_verify_depth 4;
    proxy_ssl_trusted_certificate {q(ca)};
    map $http_origin $origin_ok {{
        default 0;
        "" 1;
        "{url}" 1;
        {'"https://' + host + '" 1;' if tls and url == 'https://' + host + ':18443' else ''}
    }}
    map "$request_method:$http_sec_fetch_site" $site_ok {{
        default 0;
        ~^(GET|HEAD): 1;
        ~^[A-Z]+:(same-origin|none)?$ 1;
    }}
    server {{
        listen 127.0.0.1:{gateway_port}{' ssl' if tls else ''};
        {tls_lines}
        server_name {host};
        if ($host != {host}) {{ return 421; }}
        if ($origin_ok = 0) {{ return 403; }}
        if ($site_ok = 0) {{ return 403; }}
        auth_basic {'"MiniCDN - apresentacao"' if lab else 'off'};
        auth_basic_user_file {q(root / 'htpasswd')};
        location = /config.json {{
            limit_except GET {{ deny all; }}
            default_type application/json;
            add_header Cache-Control no-store;
            alias {q(root / 'config.json')};
        }}
        location = / {{
            limit_except GET {{ deny all; }}
            proxy_pass {portal};
        }}
        location ^~ /static/ {{
            limit_except GET {{ deny all; }}
            proxy_pass {portal};
        }}
"""
    # The existing API authenticates the fixed local ingress, Host and Origin.
    # Normalize only after this gateway has authenticated and checked the browser.
    # Header directives are all specified here to avoid NGINX inheritance surprises.
    if demo:
        operator_secret = (Path.home() / ".minicdn-operator").read_text().strip()
        if not re.fullmatch(r"[a-f0-9]{48}", operator_secret):
            raise ValueError("Arquivo de acesso do professor invalido.")
        cookie_map = ('    map $cookie_minicdn_operator $minicdn_cookie_operator {\n'
                      '        default 0;\n'
                      f'        ~^{operator_secret}$ 1;\n'
                      '    }\n')
        marker = '    server {\n'
        if head.count(marker) != 1:
            raise ValueError("Contexto NGINX inesperado.")
        head = head.replace(marker, cookie_map + marker, 1)
        config_marker = '            add_header Cache-Control no-store;\n            alias '
        if head.count(config_marker) != 1:
            raise ValueError("Localizacao config.json inesperada.")
        head = head.replace(config_marker, '            add_header X-MiniCDN-Operator $minicdn_cookie_operator always;\n' + config_marker, 1)
        head += f"""        location = /operador/{operator_secret} {{
            if ($request_method != GET) {{ return 405; }}
            add_header Set-Cookie "minicdn_operator={operator_secret}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=34560000" always;
            add_header Cache-Control no-store always;
            add_header Referrer-Policy no-referrer always;
            absolute_redirect off;
            return 303 "/#reproducao";
        }}
        location = /sair-operador {{
            add_header Set-Cookie "minicdn_operator=; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=0" always;
            add_header Cache-Control no-store always;
            absolute_redirect off;
            return 303 /;
        }}
"""
    def api(pattern, methods):
        cookie_guard = "            if ($minicdn_cookie_operator = 0) { return 403; }\n" if demo and ("/api/lab/commands" in pattern or "/api/lab/receipts/" in pattern) else ""

        if pattern.startswith("~ "):
            pattern = '~ "' + pattern[2:] + '"'
        return f"""        location {pattern} {{
{cookie_guard}            limit_except {methods} {{ deny all; }}
            proxy_set_header Host 127.0.0.1:8090;
            proxy_set_header Origin "{local}";
            proxy_set_header Connection "";
            proxy_set_header Authorization "";
            proxy_set_header Cookie "";
            proxy_set_header X-Forwarded-For "";
            proxy_set_header X-Forwarded-Host "";
            proxy_set_header X-Forwarded-Proto "";
            proxy_set_header X-MiniCDN-Control $http_x_minicdn_control;
            proxy_set_header X-MiniCDN-Public-Demo {1 if demo else 0};
            proxy_pass {portal};
        }}
"""
    head += api("= /api/presence", "GET POST")
    head += api("= /api/edges", "GET")
    head += api("= /api/observations", "POST")
    head += api("= /api/sessions", "POST")
    head += api(r"~ ^/api/sessions/[a-f0-9]{32}$", "DELETE")
    head += api(r"~ ^/api/sessions/[a-f0-9]{32}/(?:heartbeat|metrics|reassign|optimize)$", "POST")
    head += api("= /api/lab", "GET")
    # Results, receipts and command endpoints are deliberately absent unless enabled.
    if demo:
        head += api("= /api/lab/commands", "POST")
        head += api(r"~ ^/api/lab/receipts/[a-f0-9]{24}$", "GET")
        for asset in ("architecture.js", "architecture-data.js"):
            head += (
                "        location = /static/" + asset +
                ' { default_type application/javascript; return 200 "/* disabled */"; }\n'
            )
    if lab:
        head += api("= /api/lab/scenario", "POST")
        head += api("= /api/lab/commands", "POST")
        head += api(r"~ ^/api/lab/receipts/[a-f0-9]{32}$", "GET")
        head += api("= /api/lab/runs", "GET")
        head += api(r"~ ^/api/lab/runs/[a-f0-9]{32}(?:/files/(?:run|r[1-3])/[a-zA-Z0-9_.-]+)?$", "GET")
    else:
        # Avoid disclosing saved runs. Keep the UI polling contract intact.
        head += """        location = /api/lab/runs {
            limit_except GET { deny all; }
            default_type application/json;
            alias """ + q(root / "empty-runs.json") + """;
        }
"""
    def data(prefix, path, upstream):
        origin_headers = ""
        if demo and prefix == "origin" and origin == "origin.example.invalid":
            upstream = "https://127.0.0.1:47081"
            origin_headers = f"""            proxy_ssl_name {origin};
            proxy_set_header Host {origin};
            proxy_set_header Connection "";
            proxy_set_header Authorization "";
            proxy_set_header Cookie "";
            proxy_set_header X-Forwarded-For "";
            proxy_set_header X-Forwarded-Host "";
            proxy_set_header X-Forwarded-Proto "";
            proxy_set_header Origin "{local}";
"""
        guard = f"            if (!-f {q(root / 'normal-wan.enabled')}) {{ return 403; }}\n" if prefix in ("origin", "catalog") else ""
        return f"""        location ~ "^/__public/{prefix}{path}$" {{
            limit_except GET {{ deny all; }}
{guard}            rewrite ^/__public/{prefix}(/.*)$ $1 break;
{origin_headers}            proxy_pass {upstream};
        }}
"""
    for prefix, upstream in (("edge1", "http://127.0.0.1:47181"), ("edge2", "http://127.0.0.1:47182"),
                             ("experiment-origin", "http://127.0.0.1:47080"), ("origin", "https://" + origin)):
        head += data(prefix, MEDIA, upstream)
        if prefix in ("edge1", "edge2"):
            head += data(prefix, r"/_diag/(?:media|browser-cache|access)", upstream)
    head += data("catalog", "/api/v1/catalog", "https://" + catalog)
    head += data("catalog", r"/videos/[a-f0-9]{32}/[a-f0-9]{32}/cover\.jpg", "https://" + catalog)
    head += data("experiment-catalog", "/api/v1/catalog", "http://127.0.0.1:47089")
    return head + """        location / { return 404; }
    }
}
"""
