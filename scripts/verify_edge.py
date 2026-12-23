#!/usr/bin/env python3
"""Checks what the running stack shows to the outside: one port, web page, headers, client IP, container user.

    docker compose up --build -d --wait
    python3 scripts/verify_edge.py [--base-url http://127.0.0.1:18081]

Changes no data. The last check uses up this address's login attempts for one minute.
--tunnel checks the entry for Cloudflare Tunnel instead, without needing a tunnel. Start it with
    docker compose -f compose.yaml -f compose.cloudflare.yaml up -d --no-deps nginx
"""
import argparse
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request

SECURITY_HEADERS = {
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
}


def published(rows):
    """{service: [host address:port]} from the lines of `docker compose ps --format json`."""
    found = {}
    for row in rows:
        for port in row.get("Publishers") or []:
            if port.get("PublishedPort"):
                found.setdefault(row["Service"], set()).add(f"{port.get('URL')}:{port['PublishedPort']}")
    return {service: sorted(ports) for service, ports in found.items()}


def port_problems(ports, allowed=("nginx", "grafana", "prometheus")):
    problems = [f"{service} is reachable at {address}" for service, addresses in ports.items()
                for address in addresses if service not in allowed]
    problems += [f"{service} is not limited to localhost: {address}" for service, addresses in ports.items()
                 for address in addresses if not address.startswith("127.0.0.1:")]
    if "nginx" not in ports:
        problems.append("nginx publishes no port")
    return problems


def header_problems(name, headers):
    """headers: list of (name, value). Each security header must be there once, with the expected value."""
    problems = []
    for wanted, value in SECURITY_HEADERS.items():
        got = [v for k, v in headers if k.lower() == wanted.lower()]
        if len(got) != 1 or value not in got[0]:
            problems.append(f"{name}: {wanted} is {got}")
    if any(re.search(r"\d", v) for k, v in headers if k.lower() == "server"):
        problems.append(f"{name}: the Server header shows a version")
    return problems


def compose(*args):
    return subprocess.run(["docker", "compose", *args], check=True, capture_output=True, text=True, timeout=60).stdout


def fetch(url, body=None, headers=None):
    request = urllib.request.Request(url, headers={"Content-Type": "application/json", **(headers or {})},
                                     data=json.dumps(body).encode() if body else None)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.getheaders(), response.read()
    except urllib.error.HTTPError as error:
        return error.code, list(error.headers.items()), error.read()


def value(headers, name):
    return next((v for k, v in headers if k.lower() == name.lower()), "")


def tunnel_statuses(address, attempts):
    """Failed logins as cloudflared would deliver them for one visitor. Port 8088 exists inside Docker only."""
    script = (f"for i in $(seq {attempts}); do curl -s -o /dev/null -w '%{{http_code}} ' -H 'Content-Type: application/json' "
              f"-H 'CF-Connecting-IP: {address}' -H \"X-Real-IP: 203.0.113.$i\" "
              "-d '{\"email\":\"nobody@example.test\",\"password\":\"wrong-password\"}' "
              "http://nginx:8088/api/auth/login; done")
    return compose("exec", "-T", "api-1", "sh", "-c", script).split()


def check_tunnel():
    noisy, quiet = tunnel_statuses("198.51.100.7", 25), tunnel_statuses("198.51.100.8", 1)
    problems = []
    if "429" not in noisy:
        problems.append(f"one visitor is never limited: {noisy}")
    if quiet != ["401"]:
        problems.append(f"another visitor pays for the first one: {quiet}")
    print(("FAIL " if problems else "PASS ") + "visitors through the tunnel are limited one by one"
          + ("" if not problems else ": " + "; ".join(problems)))
    return 1 if problems else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:18081")
    parser.add_argument("--tunnel", action="store_true", help="check the Cloudflare Tunnel entry instead")
    args = parser.parse_args()
    if args.tunnel:
        return check_tunnel()
    base = args.base_url.rstrip("/")
    failed = 0

    def report(name, problems):
        nonlocal failed
        failed += bool(problems)
        print(("FAIL " if problems else "PASS ") + name + ("" if not problems else ": " + "; ".join(problems)))

    output = compose("ps", "--format", "json").strip()
    rows = json.loads(output) if output.startswith("[") else [json.loads(line) for line in output.splitlines()]
    report("only the web port is published, on localhost", port_problems(published(rows)))

    status, headers, page = fetch(base + "/")
    problems = header_problems("/", headers)
    if status != 200 or b'id="root"' not in page:
        problems.append(f"the web page was not served ({status})")
    if value(headers, "Cache-Control") != "no-cache":
        problems.append("the page may be cached")
    report("web page", problems)

    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.decode("utf-8", "replace"))
    problems = [] if assets else ["the page names no assets"]
    for asset in assets:
        status, headers, _ = fetch(base + asset, headers={"Accept-Encoding": "gzip"})
        problems += header_problems(asset, headers)
        if status != 200 or "immutable" not in value(headers, "Cache-Control"):
            problems.append(f"{asset}: {status}, Cache-Control {value(headers, 'Cache-Control')!r}")
        if value(headers, "Content-Encoding") != "gzip":
            problems.append(f"{asset}: not compressed")
    report("assets", problems)

    status, headers, body = fetch(base + "/api/products?page=0&size=1")
    problems = header_problems("/api/products", headers)
    if status != 200 or "items" not in json.loads(body):
        problems.append(f"API answered {status}")
    if not value(headers, "X-Request-Id"):
        problems.append("no X-Request-Id")
    report("API on the same port", problems)

    status, headers, body = fetch(base + "/config.json")
    problems = header_problems("/config.json", headers)
    if status != 200 or list(json.loads(body)) != ["turnstileSiteKey"] or "$" in body.decode():
        problems.append(f"{status} {body!r}")
    report("page settings", problems)

    report("nothing else is served", [f"{path}: {fetch(base + path)[0]}" for path in
                                      ("/actuator/health", "/actuator/prometheus", "/swagger-ui.html", "/h2-console/",
                                       "/v3/api-docs") if fetch(base + path)[0] != 404])

    users = {name: compose("exec", "-T", name, "id", "-u").strip() for name in ("api-1", "api-2")}
    report("backends do not run as root", [f"{name} has uid 0" for name, uid in users.items() if uid == "0"])

    statuses = []
    for i in range(30):
        forged = {name: f"203.0.113.{i + 1}" for name in ("X-Real-IP", "X-Forwarded-For", "CF-Connecting-IP")}
        statuses.append(fetch(base + "/api/auth/login",
                              {"email": "nobody@example.test", "password": "wrong-password"}, forged)[0])
    report("a client cannot choose its own address", [] if 429 in statuses else [f"never limited: {statuses}"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
