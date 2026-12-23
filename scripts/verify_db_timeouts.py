#!/usr/bin/env python3
"""Fault-injection checks of INFRA-01 (limits on waiting for MySQL) on throw-away Docker stacks.

    python3 scripts/verify_db_timeouts.py --all          # about 8 minutes, at most two stacks at a time
    python3 scripts/verify_db_timeouts.py --step lock    # one step

Builds the current source and starts Nginx, two backends, MySQL and Redis under a project name, ports, passwords and
volumes of its own, so the usual stack and its database are never touched. Everything it started is removed at the
end, also after an error. Results: performance/results/<UTC time>_db_timeouts/REPORT.md. Steps:

  kill       AC-1, AC-2  MySQL killed: errors within 5 s, no 504, /api/health unaffected
  kill_old   (no limit)  the same with the limits before INFRA-01 (30 s / none / none,
                         order deadline 10 s), for comparison
  pause      AC-3, AC-5  MySQL frozen under load: every answer within 20 s; both backends serve again within 30 s
  replay     AC-3, AC-4  MySQL frozen while orders are written, 20 times; every answer within 20 s,
                         resending each key gives exactly one order
  lock       AC-8        a row lock held longer than the order deadline still gives 503 after 5 s, stock unchanged
  migration  AC-10       a 20 s migration is not cut by the 10 s answer limit
"""
import argparse
import base64
import json
import os
import random
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "store-db-timeouts-check"
WEB_IMAGE = IMAGE + "-web"
PROJECT = re.compile(r"^dbtimeouts-[0-9a-f]{8}$")
BACKENDS = ("api-1", "api-2")
OLD_LIMITS = {"DB_POOL_WAIT_MS": "30000", "DB_CONNECT_TIMEOUT_MS": "0", "DB_SOCKET_TIMEOUT_MS": "0",
              "ORDER_PLACEMENT_TIMEOUT": "10s"}
KILL_BUDGET, PAUSE_BUDGET, HEALTH_P95_BUDGET, RECOVERY_BUDGET = 5.0, 20.0, 1.0, 30.0
START_STOCK = 1_000_000
STEPS = ("kill", "kill_old", "pause", "replay", "lock", "migration")
# Two groups run side by side; the steps of one group run one after the other.
GROUPS = (("kill", "pause", "lock", "kill_old"), ("migration", "replay"))


# ---------- pure helpers (unit tested in test_verify_db_timeouts.py) ----------

def own_project(name):
    """Guard before `down --volumes`: only projects this script named."""
    if not PROJECT.match(name):
        raise ValueError(f"Refusing to remove project {name!r}: not created by this script")
    return name


def summarize(samples):
    """Count, p50, p95, slowest and status counts of [{seconds, status, code}]."""
    if not samples:
        return {"n": 0, "p50": None, "p95": None, "max": None, "statuses": {}}
    seconds = sorted(sample["seconds"] for sample in samples)
    statuses = {}
    for sample in samples:
        label = f"{sample['status']} {sample['code']}".strip()
        statuses[label] = statuses.get(label, 0) + 1
    last = len(seconds) - 1
    return {"n": len(seconds), "p50": round(seconds[len(seconds) // 2], 3),
            "p95": round(seconds[min(last, int(len(seconds) * 0.95))], 3), "max": round(seconds[last], 3),
            "statuses": dict(sorted(statuses.items()))}


def judge_kill(reads, orders, health):
    """Problems against AC-1 and AC-2; an empty list means passed."""
    problems = []
    for name, samples, status, code in (("read", reads, 500, "DATABASE_ERROR"), ("order", orders, 503, "SERVICE_BUSY")):
        if not samples:
            problems.append(f"no {name} request was sent")
        slow = [s for s in samples if s["seconds"] > KILL_BUDGET]
        wrong = [s for s in samples if (s["status"], s["code"]) != (status, code)]
        if slow:
            problems.append(f"{len(slow)} {name} answers took more than {KILL_BUDGET:g} s")
        if wrong:
            problems.append(f"{len(wrong)} {name} answers were not {status} {code}")
    if any(not s["retry_after"] for s in orders):
        problems.append("an order was refused without Retry-After")
    return problems + judge_health(health)


def judge_health(health):
    problems = []
    if not health:
        return ["/api/health was never asked"]
    if any(s["status"] != 200 for s in health):
        problems.append("/api/health did not always answer 200")
    if summarize(health)["p95"] > HEALTH_P95_BUDGET:
        problems.append(f"/api/health p95 above {HEALTH_P95_BUDGET:g} s")
    return problems


def judge_pause(samples, recovery):
    """Problems against AC-3 and AC-5. `recovery` maps each backend to seconds until it served again, or None."""
    problems = judge_answers(samples)
    for backend in BACKENDS:
        seconds = recovery.get(backend)
        if seconds is None or seconds > RECOVERY_BUDGET:
            problems.append(f"{backend} did not serve within {RECOVERY_BUDGET:g} s of MySQL coming back")
    return problems


def judge_answers(samples):
    """Problems against AC-3: a frozen MySQL still leaves every request with an answer, within the budget."""
    problems = []
    if not samples:
        problems.append("no request was sent")
    unanswered = [s for s in samples if not isinstance(s["status"], int) or s["status"] in (502, 504)]
    slow = [s for s in samples if s["seconds"] > PAUSE_BUDGET]
    if unanswered:
        problems.append(f"{len(unanswered)} requests got no answer from a backend")
    if slow:
        problems.append(f"{len(slow)} answers took more than {PAUSE_BUDGET:g} s")
    return problems


def judge_replay(rounds, wanted_rounds, keys, orders, stock):
    """Problems against AC-4: one order per key and stock decreased once per order."""
    problems = []
    if rounds != wanted_rounds:
        problems.append(f"only {rounds}/{wanted_rounds} rounds ran")
    if orders != keys:
        problems.append(f"{orders} orders for {keys} keys")
    if START_STOCK - stock != orders:
        problems.append(f"stock went down by {START_STOCK - stock} for {orders} orders")
    return problems


def render(results, commit, started):
    lines = ["# Giới hạn thời gian chờ MySQL (INFRA-01)", "", f"- Thời điểm UTC: {started}",
             f"- Git commit: `{commit}`", "- Nơi chạy: Docker local, stack tạm riêng (Nginx + 2 BE + MySQL + Redis)",
             "- Lệnh: `python3 scripts/verify_db_timeouts.py`", "",
             "| Bước | Tiêu chí | Kết quả |", "|---|---|---|"]
    criteria = {"kill": "AC-1, AC-2", "kill_old": "so sánh", "pause": "AC-3, AC-5", "replay": "AC-3, AC-4", "lock": "AC-8",
                "migration": "AC-10"}
    for step in STEPS:
        if step in results:
            problems = results[step]["problems"]
            verdict = "Chỉ để so" if step == "kill_old" else (
                "Đạt" if not problems else "**Không đạt**: " + "; ".join(problems))
            lines.append(f"| `{step}` | {criteria[step]} | {verdict} |")
    lines += ["", "## Thời gian phản hồi", "",
              "| Bước | Loại request | Số lượng | p50 (s) | p95 (s) | Lâu nhất (s) | Phản hồi |",
              "|---|---|---:|---:|---:|---:|---|"]
    for step in STEPS:
        for kind, row in results.get(step, {}).get("latency", {}).items():
            statuses = ", ".join(f"{label}: {count}" for label, count in row["statuses"].items())
            lines.append(f"| `{step}` | {kind} | {row['n']} | {row['p50']} | {row['p95']} | {row['max']} | {statuses} |")
    lines += ["", "## Số đo khác", ""]
    for step in STEPS:
        for name, value in results.get(step, {}).get("facts", {}).items():
            lines.append(f"- `{step}` {name}: {value}")
    return "\n".join(lines) + "\n"


# ---------- Docker stack ----------

def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Stack:
    """One disposable stack. Use as a context manager: leaving it removes containers, network and volumes."""

    def __init__(self, limits=None, slow_migration=False):
        self.project = own_project("dbtimeouts-" + secrets.token_hex(4))
        port = free_port()
        self.base = f"http://127.0.0.1:{port}"
        self.dir = tempfile.TemporaryDirectory(prefix="dbtimeouts-")
        backend = {"image": IMAGE, "environment": {}}
        if limits == OLD_LIMITS:
            backend["environment"]["SPRING_DATASOURCE_HIKARI_VALIDATIONTIMEOUT"] = "5000"   # Hikari's default
        if slow_migration:
            folder = Path(self.dir.name) / "migration"
            folder.mkdir()
            (folder / "V900__slow_check.sql").write_text("DO SLEEP(20);\n", encoding="utf-8")
            for path in (Path(self.dir.name), folder):
                path.chmod(0o755)
            backend["volumes"] = [f"{folder}:/slow-migration:ro"]
            backend["environment"]["SPRING_FLYWAY_LOCATIONS"] = "classpath:db/migration,filesystem:/slow-migration"
        override = Path(self.dir.name) / "override.json"
        override.write_text(json.dumps(
            {"services": {**{name: backend for name in BACKENDS}, "nginx": {"image": WEB_IMAGE}}}), encoding="utf-8")
        self.command = ["docker", "compose", "-p", self.project, "-f", str(ROOT / "compose.yaml"), "-f", str(override)]
        self.env = {**os.environ, "API_HOST_PORT": str(port), "MYSQL_USER": "check_user",
                    "MYSQL_PASSWORD": secrets.token_hex(16), "MYSQL_ROOT_PASSWORD": secrets.token_hex(16),
                    "JWT_SECRET": base64.b64encode(secrets.token_bytes(48)).decode(),
                    "BOOTSTRAP_ADMIN_EMAIL": "", "BOOTSTRAP_ADMIN_PASSWORD": "",
                    # One customer places every order of a step, and nobody confirms them.
                    "ORDER_MAX_PENDING": "1000000"}
        for name in OLD_LIMITS:
            self.env.pop(name, None)
        self.env.update(limits or {})

    def compose(self, *args, check=True, timeout=300):
        done = subprocess.run([*self.command, *args], env=self.env, text=True, capture_output=True, timeout=timeout)
        if check and done.returncode != 0:
            raise RuntimeError(f"docker compose {args[0]} failed: {done.stderr[-800:]}")
        return done.stdout

    def __enter__(self):
        try:
            self.compose("up", "-d", "--no-build", "--wait", "--wait-timeout", "200")
            self.mysql_id = self.compose("ps", "-q", "mysql").strip()
            return self
        except BaseException:
            print(self.compose("logs", "--tail", "40", *BACKENDS, check=False)[-4000:], file=sys.stderr)
            self.__exit__()
            raise

    def __exit__(self, *_):
        own_project(self.project)
        subprocess.run(["docker", "unpause", getattr(self, "mysql_id", "") or "none"], capture_output=True)
        self.compose("down", "--volumes", "--remove-orphans", check=False)
        self.dir.cleanup()

    def mysql(self, action):
        """docker pause / unpause / kill / start on this stack's MySQL container."""
        subprocess.run(["docker", action, self.mysql_id], check=True, capture_output=True)

    def sql(self, query):
        return self.compose("exec", "-T", "mysql", "sh", "-c",
                            'MYSQL_PWD="$MYSQL_PASSWORD" exec mysql -N -u"$MYSQL_USER" single_store_team -e "$1"',
                            "sh", query).split()

    def started_at(self):
        return {name: subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}",
                                      self.compose("ps", "-q", name).strip()],
                                     check=True, capture_output=True, text=True).stdout.strip() for name in BACKENDS}

    def call(self, path, body=None, token=None, key=None, timeout=75):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        request = urllib.request.Request(self.base + path, headers=headers,
                                         data=json.dumps(body).encode() if body else None)
        start = time.monotonic()
        retry_after = None
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, raw, retry_after = error.code, error.read(), error.headers.get("Retry-After")
        except (OSError, ValueError) as error:
            status, raw = type(error).__name__, b""
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {}
        payload = payload if isinstance(payload, dict) else {}
        return {"seconds": time.monotonic() - start, "status": status, "code": payload.get("code") or "",
                "retry_after": retry_after, "body": payload}

    def customer(self):
        email, password = f"check-{uuid.uuid4().hex[:12]}@example.test", "Aa1!" + secrets.token_hex(8)
        created = self.call("/api/auth/register", {"fullName": "Check", "email": email, "password": password})
        if created["status"] != 201:
            raise RuntimeError(f"register returned {created['status']} {created['code']}")
        return self.call("/api/auth/login", {"email": email, "password": password})["body"]["accessToken"]

    def product(self):
        """A demo product with plenty of stock."""
        product_id = int(self.call("/api/products?page=0&size=1")["body"]["items"][0]["id"])
        self.sql(f"UPDATE products SET stock_quantity={START_STOCK} WHERE id={product_id}")
        return product_id

    def stock(self, product_id):
        return int(self.sql(f"SELECT stock_quantity FROM products WHERE id={int(product_id)}")[0])

    def order(self, token, product_id, key=None):
        return self.call("/api/orders", {"recipientName": "Check", "recipientPhone": "0901234567",
                                         "shippingAddress": "1 Check", "items": [
                                             {"productId": product_id, "quantity": 1}]},
                         token, key or "check-" + uuid.uuid4().hex)

    def read(self):
        """A search nobody made before, so it cannot come from the cache."""
        return self.call("/api/products/search?page=0&size=5&q=" + uuid.uuid4().hex[:12])

    def health(self):
        return self.call("/api/health")

    def recovery(self, since, limit=60):
        """Seconds from `since` until each backend, asked directly, answers a database read."""
        found = dict.fromkeys(BACKENDS)
        while time.monotonic() - since < limit and None in found.values():
            for backend in (name for name, seconds in found.items() if seconds is None):
                url = "http://127.0.0.1:8080/api/products/search?page=0&size=1&q=" + uuid.uuid4().hex[:12]
                try:
                    code = self.compose("exec", "-T", backend, "curl", "-s", "-o", "/dev/null", "-m", "5",
                                        "-w", "%{http_code}", url, check=False, timeout=15).strip()
                except subprocess.TimeoutExpired:
                    code = ""
                if code == "200":
                    found[backend] = round(time.monotonic() - since, 1)
            time.sleep(0.3)
        return found


class Load:
    """Sends each kind of request at a fixed rate, whatever the answers do."""

    def __init__(self, **kinds):
        self.kinds = kinds   # name: (function, requests per second)
        self.samples = {name: [] for name in kinds}
        self.lock = threading.Lock()

    def run(self, seconds):
        due = sorted((index / rate, name) for name, (_, rate) in self.kinds.items()
                     for index in range(int(seconds * rate)))
        begin, threads = time.monotonic(), []
        for at, name in due:
            time.sleep(max(0.0, begin + at - time.monotonic()))
            threads.append(threading.Thread(target=self.one, args=(name,), daemon=True))
            threads[-1].start()
        for thread in threads:
            thread.join()
        return self.samples

    def one(self, name):
        sample = self.kinds[name][0]()
        with self.lock:
            self.samples[name].append(sample)


# ---------- steps: each returns {problems, latency, facts} ----------

def step_kill(stack, args):
    token, product_id = stack.customer(), stack.product()
    if stack.read()["status"] != 200 or stack.order(token, product_id)["status"] != 201:
        raise RuntimeError("the stack does not work before the fault")
    stack.mysql("kill")
    time.sleep(1)
    samples = Load(read=(stack.read, 40), order=(lambda: stack.order(token, product_id), 1),
                   health=(stack.health, 1)).run(args.seconds)
    stack.mysql("start")
    recovery = stack.recovery(time.monotonic(), limit=90)
    return {"problems": judge_kill(samples["read"], samples["order"], samples["health"]),
            "latency": {kind: summarize(rows) for kind, rows in samples.items()},
            "facts": {"phục vụ lại sau khi MySQL chạy (s)": recovery}}


def step_pause(stack, args):
    token, product_id = stack.customer(), stack.product()
    started = stack.started_at()
    load = Load(read=(stack.read, 20), order=(lambda: stack.order(token, product_id), 20), health=(stack.health, 1))
    runner = threading.Thread(target=load.run, args=(max(10, args.seconds - 15),))
    runner.start()
    time.sleep(3)
    stack.mysql("pause")
    paused = time.monotonic()
    runner.join()
    time.sleep(max(0.0, paused + args.seconds - time.monotonic()))
    stack.mysql("unpause")
    recovery = stack.recovery(time.monotonic())
    problems = judge_pause(load.samples["read"] + load.samples["order"], recovery) + judge_health(load.samples["health"])
    if stack.started_at() != started:
        problems.append("a backend was restarted")
    return {"problems": problems, "latency": {kind: summarize(rows) for kind, rows in load.samples.items()},
            "facts": {"phục vụ lại sau khi MySQL hết treo (s)": recovery}}


def resend(stack, token, product_id, key, limit=40):
    """What a client does after an unclear failure: the same request and key until it gets the order."""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if stack.order(token, product_id, key)["status"] in (200, 201):
            return True
        time.sleep(0.5)
    return False


def step_replay(stack, args):
    token, product_id = stack.customer(), stack.product()
    keys, answers, failed, stored, unresolved, done = 0, [], [], 0, 0, 0
    for _ in range(args.rounds):
        batch = {"check-" + uuid.uuid4().hex: None for _ in range(16)}
        threads = []

        def send(key, delay):
            time.sleep(delay)
            batch[key] = stack.order(token, product_id, key)

        for index, key in enumerate(batch):
            threads.append(threading.Thread(target=send, args=(key, index * 0.04)))
            threads[-1].start()
        time.sleep(random.uniform(0.05, 0.5))
        stack.mysql("pause")
        for thread in threads:
            thread.join()
        stack.mysql("unpause")
        stack.recovery(time.monotonic())
        time.sleep(1)   # what MySQL had already received is finished by now
        lost = [key for key, answer in batch.items() if answer["status"] != 201]
        failed += [batch[key] for key in lost]
        answers += batch.values()
        if lost:
            stored += int(stack.sql("SELECT COUNT(*) FROM idempotency_keys WHERE order_id IS NOT NULL AND "
                                    f"idem_key IN ({','.join(repr(key) for key in lost)})")[0])
        unresolved += sum(not resend(stack, token, product_id, key) for key in lost)
        keys += len(batch)
        done += 1
    orders = int(stack.sql("SELECT COUNT(*) FROM orders")[0])
    problems = judge_replay(done, args.rounds, keys, orders, stack.stock(product_id)) + judge_answers(answers)
    if unresolved:
        problems.append(f"{unresolved} keys never got their order")
    if not failed:
        problems.append("no order was hit by the freeze, nothing was checked")
    return {"problems": problems, "latency": {"order bị treo": summarize(failed)},
            "facts": {"số lần treo": done, "số key": keys, "số đơn trong DB": orders,
                      "đơn đã lưu mà client nhận lỗi": stored}}


def step_lock(stack, args):
    token, product_id = stack.customer(), stack.product()
    holder = threading.Thread(target=stack.sql, args=(
        f"START TRANSACTION; SELECT id FROM products WHERE id={product_id} FOR UPDATE; DO SLEEP(12); ROLLBACK",))
    holder.start()
    time.sleep(2)
    answer = stack.order(token, product_id)
    holder.join()
    after = stack.stock(product_id)
    again = stack.order(token, product_id)
    problems = []
    if (answer["status"], answer["code"]) != (503, "SERVICE_BUSY") or not answer["retry_after"]:
        problems.append(f"blocked order got {answer['status']} {answer['code']}")
    if not 4 <= answer["seconds"] <= 8:
        problems.append(f"blocked order answered after {answer['seconds']:.1f} s, expected about 5 s")
    if after != START_STOCK:
        problems.append("stock changed although the order was refused")
    if again["status"] != 201:
        problems.append(f"order after the lock was released got {again['status']}")
    return {"problems": problems, "latency": {"order chờ khoá": summarize([answer])}, "facts": {}}


def step_migration(stack, args):
    row = stack.sql("SELECT success, execution_time FROM flyway_schema_history WHERE version='900'")
    ok = len(row) == 2 and row[0] == "1" and int(row[1]) >= 20_000
    return {"problems": [] if ok else [f"slow migration did not finish: {row}"], "latency": {},
            "facts": {"migration chạy (ms)": row[1] if len(row) == 2 else None}}


FUNCTIONS = {"kill": step_kill, "kill_old": step_kill, "pause": step_pause, "replay": step_replay, "lock": step_lock,
             "migration": step_migration}


def run_group(steps, args, results):
    """Steps with the same limits share a stack."""
    stacks = {}
    for step in steps:
        stacks.setdefault(step == "kill_old", []).append(step)
    for old, names in stacks.items():
        try:
            with Stack(OLD_LIMITS if old else None, slow_migration="migration" in names) as stack:
                for name in names:
                    print(f"[{stack.project}] {name} ...", flush=True)
                    results[name] = FUNCTIONS[name](stack, args)
                    print(f"[{stack.project}] {name}: {json.dumps(results[name], ensure_ascii=False)}", flush=True)
        except Exception as error:   # reported as a failed step; the other group goes on
            traceback.print_exc()
            for name in names:
                results.setdefault(name, {"problems": ["stopped: " + " ".join(str(error).split())], "latency": {}, "facts": {}})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--step", action="append", choices=STEPS, default=[])
    parser.add_argument("--rounds", type=int, default=20, help="freezes in step replay")
    parser.add_argument("--seconds", type=int, default=60, help="length of the outage in steps kill and pause")
    parser.add_argument("--no-report", action="store_true", help="only print, e.g. for a short trial")
    args = parser.parse_args(argv)
    wanted = STEPS if args.all else tuple(args.step)
    if not wanted:
        parser.error("choose --all or --step")
    started = datetime.now(timezone.utc)
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(ROOT)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["docker", "build", "-q", "-t", WEB_IMAGE, "-f", str(ROOT / "docker" / "web.Dockerfile"), str(ROOT)],
                   check=True, stdout=subprocess.DEVNULL)
    results = {}
    groups = [[step for step in group if step in wanted] for group in GROUPS]
    threads = [threading.Thread(target=run_group, args=(group, args, results)) for group in groups if group]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    subprocess.run(["docker", "image", "rm", IMAGE, WEB_IMAGE], capture_output=True)
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True, capture_output=True).stdout.strip()
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "-uno"], text=True, capture_output=True).stdout:
        commit += " + thay đổi chưa commit"
    report = render(results, commit, started.isoformat(timespec="seconds"))
    print(report)
    if not args.no_report:
        folder = ROOT / "performance" / "results" / f"{started:%Y%m%dT%H%M%SZ}_db_timeouts"
        folder.mkdir(parents=True)
        (folder / "REPORT.md").write_text(report, encoding="utf-8")
        print(f"Saved {folder.relative_to(ROOT)}/REPORT.md")
    failed = [step for step in wanted if step != "kill_old" and results[step]["problems"]]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
