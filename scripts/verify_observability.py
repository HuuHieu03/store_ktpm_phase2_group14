#!/usr/bin/env python3
"""Fault-injection checks of OBS-01 (monitoring) on the Docker stack with the monitoring overlay.

    docker compose -f compose.yaml -f compose.monitoring.yaml up --build -d --wait
    python3 scripts/verify_observability.py --all

Each step stops, pauses or starts containers of this project only (mysql, redis, api-2) and puts them back. The
results go to performance/results/<UTC time>_obs/summary.json. Steps (spec OBS-01):

  --healthy        AC-1   both backends live and ready, both scraped by Prometheus
  --fault mysql    AC-2   MySQL stopped: readiness 503 within 10 s, liveness stays 200, back within 30 s
  --fault redis    AC-3   Redis stopped: still ready, Redis fallbacks counted per component
  --idle-queries   AC-5   database queries per minute while idle (health checks included)
  --exposure       AC-13  actuator not reachable through Nginx; no e-mail or JWT in logs and metrics
  --request-id     AC-10, AC-12  every response through Nginx carries X-Request-Id; the client value is replaced
  --trace          AC-11  20 random error responses under load: one grep finds the Nginx line and the backend lines
  --alerts         AC-9   C-1 to C-4 fire within 30 s under load and clear once the fault is gone
                         (C-3: MySQL made read-only while cart writes flood in; read_only is put back)
"""
import argparse
import json
import random
import re
import secrets
import shlex
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ["docker", "compose", "-f", str(ROOT / "compose.yaml"), "-f", str(ROOT / "compose.monitoring.yaml")]
BACKENDS = ("api-1", "api-2")
GENERATED_ID = re.compile(r"^[0-9a-f]{32}$")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
JWT = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
NGINX_LINE = re.compile(r'"(?P<request>[^"]*)" (?P<status>\d{3}) \d+ rid=(?P<rid>\S+) upstream=(?P<upstream>.+?) '
                        r'ustatus=(?P<ustatus>.+?) urt=(?P<urt>.+?) rt=(?P<rt>\S+)')
ALERT_BUDGET_SECONDS = 30


# ---------- pure helpers (unit tested in test_verify_observability.py) ----------

def parse_nginx_line(line):
    """Fields of one access log line in the `obs` format of docker/nginx.conf, or None."""
    match = NGINX_LINE.search(line)
    if not match:
        return None
    fields = match.groupdict()
    fields["status"] = int(fields["status"])
    fields["upstreams"] = [part.strip() for part in fields["upstream"].split(",") if part.strip() != "-"]
    return fields


def metric_sum(exposition, name, **labels):
    """Sum of the samples of `name` whose labels include every given label=value."""
    total = 0.0
    for line in exposition.splitlines():
        if line.startswith("#") or not line.startswith(name):
            continue
        match = re.match(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{(.*)\})? (\S+)$", line)
        if not match or match.group(1) != name:
            continue
        found = match.group(3) or ""
        if all(f'{key}="{value}"' in found for key, value in labels.items()):
            total += float(match.group(4))
    return total


def alert_states(alerts_json, **labels):
    """{alertname: state} of the Prometheus /api/v1/alerts answer, keeping alerts whose labels match."""
    states = {}
    for alert in alerts_json.get("data", {}).get("alerts", []):
        alert_labels = alert.get("labels", {})
        if all(alert_labels.get(key) == value for key, value in labels.items()):
            name = alert_labels.get("alertname")
            if states.get(name) != "firing":
                states[name] = alert.get("state")
    return states


def personal_data(text):
    """E-mail addresses and JWT-looking strings found in `text` (spec AC-13)."""
    return sorted(set(EMAIL.findall(text))) + sorted(set(JWT.findall(text)))


def queries_per_minute(before, after, seconds, own_queries=1):
    """Statements per minute between two `Questions` readings, minus the readings themselves."""
    return round((after - before - own_queries) * 60.0 / seconds, 1)


# ---------- Docker and HTTP plumbing ----------

def compose(*args, check=True, capture=True, timeout=300):
    result = subprocess.run(COMPOSE + list(args), cwd=ROOT, text=True, timeout=timeout,
                            capture_output=capture)
    if check and result.returncode != 0:
        raise RuntimeError(f"docker compose {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout if capture else ""


def management(service, path):
    """(HTTP status, seconds) of a GET on the management port, run inside the backend container."""
    out = compose("exec", "-T", service, "curl", "-s", "-o", "/dev/null", "-m", "10",
                  "-w", "%{http_code} %{time_total}", f"http://127.0.0.1:8081{path}", check=False)
    try:
        code, seconds = out.split()
        return int(code), float(seconds)
    except ValueError:
        return 0, 10.0


def management_body(service, path):
    return compose("exec", "-T", service, "curl", "-s", "-m", "10", f"http://127.0.0.1:8081{path}", check=False)


def mysql_status(variable):
    out = compose("exec", "-T", "mysql", "sh", "-c",
                  f'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -N -e "SHOW GLOBAL STATUS LIKE \'{variable}\'"')
    return int(out.split()[-1])


def http(base_url, path, method="GET", body=None, token=None, headers=None, timeout=15):
    """(status, headers, parsed JSON body or None) of one request; network errors give status 0."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base_url + path, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", "Bearer " + token)
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw, status, response_headers = response.read(), response.status, response.headers
    except urllib.error.HTTPError as error:
        raw, status, response_headers = error.read(), error.code, error.headers
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return 0, {}, None
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = None
    return status, response_headers, parsed


def prometheus(prom_url, path):
    with urllib.request.urlopen(prom_url + path, timeout=10) as response:
        return json.load(response)


def wait_until(predicate, timeout, interval=0.5):
    """Seconds until predicate() is true, or None after `timeout` seconds."""
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        if predicate():
            return round(time.monotonic() - start, 1)
        time.sleep(interval)
    return None


class Customer:
    """One registered customer and its token; retries when the auth rate limit (20/min) answers 429."""

    def __init__(self, base_url):
        self.email = f"obs-{uuid.uuid4().hex[:12]}@example.test"
        self.password = "Obs@" + secrets.token_hex(12)
        self._call(base_url, "/api/auth/register",
                   {"fullName": "OBS-01 check", "email": self.email, "password": self.password}, 201)
        _, _, body = self._call(base_url, "/api/auth/login", {"email": self.email, "password": self.password}, 200)
        self.token = body["accessToken"]

    @staticmethod
    def _call(base_url, path, body, expected):
        for _ in range(3):
            status, headers, parsed = http(base_url, path, "POST", body)
            if status == expected:
                return status, headers, parsed
            if status == 429:
                time.sleep(int(headers.get("Retry-After", "60")) + 1)
                continue
            break
        raise RuntimeError(f"{path} answered {status}, expected {expected}")


class Load:
    """Background traffic through Nginx; keeps every error response (status, header id, body id)."""

    def __init__(self, base_url, token, product_ids, threads, with_errors=False):
        self.base_url, self.token, self.products = base_url, token, product_ids
        self.threads, self.with_errors = threads, with_errors
        self.stop_flag = threading.Event()
        self.lock = threading.Lock()
        self.statuses, self.errors = {}, []
        self.workers = []

    def _one(self, rng):
        roll = rng.random()
        if self.with_errors and roll < 0.15:
            return http(self.base_url, f"/api/products/{rng.randint(900_000, 999_999)}")
        if self.with_errors and roll < 0.25:
            return http(self.base_url, "/api/users/me")
        if roll < 0.55:
            return http(self.base_url, f"/api/products?page=0&size=10&q={rng.choice(['', 'a', 'e', 'o'])}")
        if roll < 0.80:
            return http(self.base_url, f"/api/products/{rng.choice(self.products)}")
        return http(self.base_url, "/api/users/me", token=self.token)

    def _run(self, seed):
        rng = random.Random(seed)
        while not self.stop_flag.is_set():
            status, headers, body = self._one(rng)
            with self.lock:
                self.statuses[status] = self.statuses.get(status, 0) + 1
                if status >= 400 or status == 0:
                    self.errors.append({"status": status, "at": time.monotonic(),
                                        "header": headers.get("X-Request-Id") if headers else None,
                                        "body": (body or {}).get("requestId") if isinstance(body, dict) else None})

    def first_error_since(self, since, low=500, high=599):
        with self.lock:
            times = [e["at"] for e in self.errors if low <= e["status"] <= high and e["at"] >= since]
        return min(times) if times else None

    def __enter__(self):
        for seed in range(self.threads):
            worker = threading.Thread(target=self._run, args=(seed,), daemon=True)
            worker.start()
            self.workers.append(worker)
        return self

    def __exit__(self, *exc):
        self.stop_flag.set()
        for worker in self.workers:
            worker.join(timeout=20)


def product_ids(base_url):
    _, _, body = http(base_url, "/api/products?page=0&size=50")
    return [item["id"] for item in body["items"]]


def backend_ips():
    """{container IP: service} for the two backends, to read Nginx's $upstream_addr."""
    ips = {}
    for service in BACKENDS:
        container = compose("ps", "-q", service).strip()
        ip = subprocess.run(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                             container], text=True, capture_output=True, check=True).stdout.strip()
        ips[ip] = service
    return ips


def ensure_up(*services):
    compose("unpause", *services, check=False)
    compose("start", *services, check=False)
    compose("up", "-d", "--wait", "--wait-timeout", "180", *services, timeout=240)


# ---------- steps ----------

def step_healthy(args):
    probes = {service: {"liveness": management(service, "/actuator/health/liveness")[0],
                        "readiness": management(service, "/actuator/health/readiness")[0]} for service in BACKENDS}
    targets = prometheus(args.prometheus, "/api/v1/targets")["data"]["activeTargets"]
    scraped = {target["labels"]["instance"]: target["health"] for target in targets}
    ok = all(p == {"liveness": 200, "readiness": 200} for p in probes.values()) \
        and scraped.get("api-1:8081") == "up" and scraped.get("api-2:8081") == "up"
    return {"pass": ok, "probes": probes, "prometheus_targets": scraped}


def step_fault_mysql(args):
    result = {"readiness_503_after_s": {}, "liveness": {}, "max_readiness_answer_s": 0.0}
    started = time.monotonic()
    compose("stop", "mysql")
    try:
        pending = set(BACKENDS)
        while pending and time.monotonic() - started < 30:
            for service in list(pending):
                code, seconds = management(service, "/actuator/health/readiness")
                result["max_readiness_answer_s"] = max(result["max_readiness_answer_s"], seconds)
                if code == 503:
                    result["readiness_503_after_s"][service] = round(time.monotonic() - started, 1)
                    pending.discard(service)
            time.sleep(0.5)
        for service in BACKENDS:
            result["liveness"][service] = management(service, "/actuator/health/liveness")[0]
    finally:
        compose("up", "-d", "--wait", "--wait-timeout", "180", "mysql", timeout=240)
    mysql_back = time.monotonic()
    result["ready_again_after_mysql_up_s"] = {
        service: wait_until(lambda s=service: management(s, "/actuator/health/readiness")[0] == 200, 60)
        for service in BACKENDS}
    result["mysql_restart_s"] = round(mysql_back - started, 1)
    result["pass"] = (len(result["readiness_503_after_s"]) == 2
                      and max(result["readiness_503_after_s"].values()) <= 10
                      and all(code == 200 for code in result["liveness"].values())
                      and result["max_readiness_answer_s"] <= 5
                      and all(s is not None and s <= 30 for s in result["ready_again_after_mysql_up_s"].values()))
    return result


def fallback_counts(service):
    text = management_body(service, "/actuator/prometheus")
    return {component: metric_sum(text, "store_redis_fallback_total", component=component)
            for component in ("rate_limit", "product_cache", "token_revocation")}


def step_fault_redis(args):
    customer = Customer(args.base_url)
    ids = product_ids(args.base_url)
    before = {service: fallback_counts(service) for service in BACKENDS}
    readiness = {}
    compose("stop", "redis")
    try:
        for i in range(20):
            http(args.base_url, "/api/users/me", token=customer.token)
            http(args.base_url, f"/api/products/{ids[i % len(ids)]}")
        http(args.base_url, "/api/auth/login", "POST", {"email": customer.email, "password": customer.password})
        readiness = {service: management(service, "/actuator/health/readiness")[0] for service in BACKENDS}
        after = {service: fallback_counts(service) for service in BACKENDS}
    finally:
        ensure_up("redis")
    grown = {component: sum(after[s][component] - before[s][component] for s in BACKENDS)
             for component in ("rate_limit", "product_cache", "token_revocation")}
    return {"pass": all(code == 200 for code in readiness.values()) and grown["token_revocation"] > 0
            and grown["product_cache"] > 0 and grown["rate_limit"] > 0,
            "readiness_while_redis_down": readiness, "fallbacks_counted": grown}


def statements_by_host():
    """{(host, event): count} of SELECT statements and pings per client host (performance_schema)."""
    out = compose("exec", "-T", "mysql", "sh", "-c",
                  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -N -e "SELECT HOST, EVENT_NAME, COUNT_STAR '
                  'FROM performance_schema.events_statements_summary_by_host_by_event_name '
                  'WHERE EVENT_NAME IN (\'statement/sql/select\', \'statement/com/Ping\') AND HOST IS NOT NULL"')
    counts = {}
    for line in out.splitlines():
        host, event, count = line.split("\t")
        counts[(host, event)] = int(count)
    return counts


def per_minute_from(before, after, hosts, event, seconds):
    """Statements per minute of `event` sent by `hosts`, between two statements_by_host() readings."""
    grown = sum(after.get((host, event), 0) - before.get((host, event), 0) for host in hosts)
    return round(grown * 60.0 / seconds, 1)


def step_idle_queries(args):
    # Only what the backends send counts (spec AC-5: queries caused by the backends' health checks). The MySQL
    # container's own Docker healthcheck (a mysql client every 5 s from 127.0.0.1) is reported apart.
    seconds = args.idle_minutes * 60
    hosts = list(backend_ips())
    before_questions, before = mysql_status("Questions"), statements_by_host()
    time.sleep(seconds)
    after_questions, after = mysql_status("Questions"), statements_by_host()
    selects = per_minute_from(before, after, hosts, "statement/sql/select", seconds)
    return {"pass": selects <= 30, "backend_queries_per_minute": selects,
            "backend_pings_per_minute": per_minute_from(before, after, hosts, "statement/com/Ping", seconds),
            "mysql_own_healthcheck_selects_per_minute": per_minute_from(
                before, after, ["127.0.0.1", "localhost"], "statement/sql/select", seconds),
            "all_clients_questions_per_minute": queries_per_minute(before_questions, after_questions, seconds),
            "window_s": seconds, "backend_hosts": hosts,
            "expected": "2 backends x 12 probes/min = 24 SELECT 1 (+ 24 connection pings)"}


def step_exposure(args):
    through_nginx = {path: http(args.base_url, path)[0]
                     for path in ("/actuator/prometheus", "/actuator/health", "/actuator/health/readiness")}
    logs = compose("logs", "--no-log-prefix", "nginx", *BACKENDS)
    metrics = "".join(management_body(service, "/actuator/prometheus") for service in BACKENDS)
    found = {"logs": personal_data(logs), "metrics": personal_data(metrics)}
    return {"pass": all(code == 404 for code in through_nginx.values()) and not found["logs"] and not found["metrics"],
            "actuator_through_nginx": through_nginx, "personal_data_found": found}


def check_ids(samples):
    """Every response has a generated id in the header; ApiError bodies repeat it."""
    bad = [s for s in samples if not (s["header"] and GENERATED_ID.match(s["header"]))
           or (s["body"] is not None and s["body"] != s["header"])]
    return bad


def step_request_id(args):
    customer = Customer(args.base_url)
    ids = product_ids(args.base_url)
    order = {"recipientName": "OBS", "recipientPhone": "0900000000", "shippingAddress": "OBS-01",
             "items": [{"productId": ids[0], "quantity": 1_000_000}]}
    calls = {
        200: lambda: http(args.base_url, "/api/products?size=1"),
        400: lambda: http(args.base_url, "/api/auth/register", "POST", {}),
        401: lambda: http(args.base_url, "/api/users/me"),
        403: lambda: http(args.base_url, "/api/admin/orders", token=customer.token),
        404: lambda: http(args.base_url, "/api/products/999999"),
        409: lambda: http(args.base_url, "/api/orders", "POST", order, token=customer.token),
    }
    samples = []
    for expected, call in calls.items():
        status, headers, body = call()
        samples.append({"expected": expected, "status": status, "header": headers.get("X-Request-Id"),
                        "body": body.get("requestId") if isinstance(body, dict) else None})
    for _ in range(25):   # the auth rate limit allows 20 per minute and per IP
        status, headers, body = http(args.base_url, "/api/auth/login", "POST",
                                     {"email": customer.email, "password": "wrong-" + secrets.token_hex(4)})
        if status == 429:
            samples.append({"expected": 429, "status": status, "header": headers.get("X-Request-Id"),
                            "body": body.get("requestId") if isinstance(body, dict) else None})
            break
    status, headers, _ = http(args.base_url, "/api/products/999999", headers={"X-Request-Id": "client-abc"})
    replaced = headers.get("X-Request-Id")
    statuses_ok = all(s["status"] == s["expected"] for s in samples) and any(s["status"] == 429 for s in samples)
    bad = check_ids(samples)
    return {"pass": statuses_ok and not bad and bool(replaced) and replaced != "client-abc"
            and bool(GENERATED_ID.match(replaced)),
            "responses": samples, "client_id_replaced_by": replaced, "bad": bad}


def step_trace(args):
    customer = Customer(args.base_url)
    ids = product_ids(args.base_url)
    since = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with Load(args.base_url, customer.token, ids, threads=50, with_errors=True) as load:
        time.sleep(30)
    with_ids = [e for e in load.errors if e["header"]]
    sample = random.Random(14).sample(with_ids, min(20, len(with_ids)))
    ips = backend_ips()
    checked = []
    for error in sample:
        rid = error["header"]
        command = shlex.join(COMPOSE + ["logs", "--no-log-prefix", "--since", since, "nginx", "api-1", "api-2"]) \
            + " | grep -F " + shlex.quote(rid)
        lines = subprocess.run(command, shell=True, cwd=ROOT, text=True, capture_output=True).stdout.splitlines()
        nginx = [parsed for parsed in map(parse_nginx_line, lines) if parsed and parsed["rid"] == rid]
        backend_lines = [line for line in lines if parse_nginx_line(line) is None]
        served_by = ips.get(nginx[-1]["upstreams"][-1].split(":")[0]) if nginx and nginx[-1]["upstreams"] else None
        ok = (len(nginx) == 1 and served_by is not None and len(backend_lines) >= 1
              and all(f"[{served_by},{rid}]" in line for line in backend_lines))
        checked.append({"request_id": rid, "status": error["status"], "nginx_lines": len(nginx),
                        "served_by": served_by, "backend_lines": len(backend_lines), "pass": ok})
    return {"pass": len(checked) == 20 and all(c["pass"] for c in checked), "requests_sent": load.statuses,
            "errors_seen": len(load.errors), "checked": checked, "command": "docker compose logs ... | grep -F <id>"}


def watch_alert(args, name, labels, fault, recover, resolve_timeout=150):
    """Seconds from the fault to `name` firing, then from recovery to the alert being gone."""
    def state():
        return alert_states(prometheus(args.prometheus, "/api/v1/alerts"), alertname=name, **labels).get(name)
    fault()
    try:
        fired = wait_until(lambda: state() == "firing", 60, interval=1)
    finally:
        recover()
    cleared = wait_until(lambda: state() is None, resolve_timeout, interval=1)
    return {"alert": name, "labels": labels, "firing_after_s": fired, "cleared_after_recovery_s": cleared,
            "pass": fired is not None and fired <= ALERT_BUDGET_SECONDS and cleared is not None}


def mysql_read_only(on):
    value = "ON" if on else "OFF"
    statement = f"SET GLOBAL super_read_only={value}" if on else "SET GLOBAL super_read_only=OFF; SET GLOBAL read_only=OFF"
    compose("exec", "-T", "mysql", "sh", "-c", f'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "{statement}"')


def flood_5xx(args, token, product_id, states, threads=50):
    """A sustained 5xx rate: MySQL turned read-only (like a primary demoted by a failover), then cart writes
    flood in and each fails at once with 500 DATABASE_ERROR. Runs until High5xxRate fires (or 90 s)."""
    stop = threading.Event()
    lock = threading.Lock()
    first_5xx, statuses = [], {}

    def run():
        while not stop.is_set():
            status = http(args.base_url, f"/api/cart/items/{product_id}", "PUT", {"quantity": 1}, token=token)[0]
            with lock:
                statuses[status] = statuses.get(status, 0) + 1
                if status >= 500 and not first_5xx:
                    first_5xx.append(time.monotonic())

    workers = [threading.Thread(target=run, daemon=True) for _ in range(threads)]
    started = time.monotonic()
    fired_at = None
    mysql_read_only(True)
    try:
        for worker in workers:
            worker.start()
        while time.monotonic() - started < 90:
            if states().get("High5xxRate") == "firing":
                fired_at = time.monotonic()
                break
            time.sleep(1)
    finally:
        stop.set()
        for worker in workers:
            worker.join(timeout=30)
        mysql_read_only(False)
    cleared = wait_until(lambda: states().get("High5xxRate") is None, 150, interval=1)
    after_first = None if fired_at is None or not first_5xx else round(fired_at - first_5xx[0], 1)
    return {"alert": "High5xxRate", "firing_after_first_5xx_s": after_first,
            "read_only_to_first_5xx_s": None if not first_5xx else round(first_5xx[0] - started, 1),
            "cleared_after_recovery_s": cleared, "flood_statuses": statuses,
            "pass": after_first is not None and after_first <= ALERT_BUDGET_SECONDS and cleared is not None}


def step_alerts(args):
    customer = Customer(args.base_url)
    ids = product_ids(args.base_url)
    results = []
    with Load(args.base_url, customer.token, ids, threads=30) as load:
        time.sleep(10)
        results.append(dict(watch_alert(args, "BackendDown", {"instance": "api-2:8081"},
                                        lambda: compose("pause", "api-2"), lambda: compose("unpause", "api-2")),
                            case="C-1 pause api-2"))
        results.append(dict(watch_alert(args, "BackendDown", {"instance": "api-2:8081"},
                                        lambda: compose("stop", "api-2"), lambda: ensure_up("api-2")),
                            case="C-1 stop api-2"))
        def states():
            return alert_states(prometheus(args.prometheus, "/api/v1/alerts"))

        # C-2: MySQL stopped. While it is down, also record whether the 5xx alert fires: requests then hang for
        # Hikari's connectionTimeout (30 s) instead of failing, so few 5xx reach the clients (an observation for
        # the ADR, not a pass condition: it is the missing fail fast of Q12).
        started = time.monotonic()
        fired = {}
        compose("stop", "mysql")
        try:
            while time.monotonic() - started < 90 and "BackendNotReady" not in fired or \
                    time.monotonic() - started < 60:
                current = states()
                for name in ("BackendNotReady", "High5xxRate"):
                    if name not in fired and current.get(name) == "firing":
                        fired[name] = time.monotonic()
                time.sleep(1)
        finally:
            ensure_up("mysql")
        cleared = wait_until(lambda: not {"BackendNotReady", "High5xxRate"} & set(states()), 150, interval=1)
        first_5xx = load.first_error_since(started)
        not_ready = round(fired["BackendNotReady"] - started, 1) if "BackendNotReady" in fired else None
        results.append({"case": "C-2 stop mysql", "alert": "BackendNotReady", "firing_after_s": not_ready,
                        "cleared_after_recovery_s": cleared,
                        "pass": not_ready is not None and not_ready <= ALERT_BUDGET_SECONDS and cleared is not None})
        observations = {"mysql_down_5xx": {
            "mysql_stop_to_first_5xx_s": None if first_5xx is None else round(first_5xx - started, 1),
            "high5xx_fired_within_60s_after_s": round(fired["High5xxRate"] - started, 1)
            if "High5xxRate" in fired else None,
            "note": "requests hang up to Hikari connectionTimeout (30 s) instead of failing fast (Q12)"}}

        # C-3: a sustained 5xx rate (read-only MySQL, cart writes fail at once); the time runs from the first 5xx
        # a client sees to the alert firing.
        results.append(dict(flood_5xx(args, customer.token, ids[0], states), case="C-3 500 from a read-only MySQL"))
        results.append(dict(watch_alert(args, "TokenRevocationFallback", {},
                                        lambda: compose("stop", "redis"), lambda: ensure_up("redis")),
                            case="C-4 stop redis"))
    return {"pass": all(r["pass"] for r in results), "cases": results, "observations": observations,
            "requests_during_alerts": load.statuses}


STEPS = {"healthy": step_healthy, "fault_mysql": step_fault_mysql, "fault_redis": step_fault_redis,
         "idle_queries": step_idle_queries, "exposure": step_exposure, "request_id": step_request_id,
         "trace": step_trace, "alerts": step_alerts}
ALL_ORDER = ("healthy", "exposure", "request_id", "trace", "fault_mysql", "fault_redis", "alerts", "idle_queries")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:18081")
    parser.add_argument("--prometheus", default="http://127.0.0.1:9090")
    parser.add_argument("--out", help="result folder (default performance/results/<UTC>_obs)")
    parser.add_argument("--idle-minutes", type=float, default=5)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--fault", action="append", choices=("mysql", "redis"), default=[])
    for name in ("healthy", "idle-queries", "exposure", "request-id", "trace", "alerts"):
        parser.add_argument("--" + name, action="store_true")
    args = parser.parse_args(argv)

    chosen = list(ALL_ORDER) if args.all else (
        [name for name in ("healthy", "exposure", "request_id", "trace") if getattr(args, name)]
        + ["fault_" + fault for fault in args.fault]
        + [name for name in ("alerts", "idle_queries") if getattr(args, name)])
    if not chosen:
        parser.error("choose at least one step, or --all")

    out = Path(args.out) if args.out else ROOT / "performance" / "results" / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_obs")
    out.mkdir(parents=True, exist_ok=True)
    summary = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "base_url": args.base_url,
               "git_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                            capture_output=True).stdout.strip(), "steps": {}}
    for name in chosen:
        print(f"== {name}", flush=True)
        try:
            result = STEPS[name](args)
        except Exception as error:   # keep going: one broken step must not hide the others
            result = {"pass": False, "error": repr(error)}
        summary["steps"][name] = result
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary["pass"] = all(step["pass"] for step in summary["steps"].values())
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{'PASS' if summary['pass'] else 'FAIL'}: {out / 'summary.json'}")
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
