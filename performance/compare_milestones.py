#!/usr/bin/env python3
"""Runs the same load against several versions of the system on one machine and compares them step by step.

    python performance/compare_milestones.py --work <empty folder> [--rounds 3] [--only final,baseline]

Every run gets a new MySQL, Redis and backend, the same CPUs and memory, and the workload of the Kaggle runs
(locustfile.py, locustfile_hotspot.py). Rounds go through the versions forwards, then backwards, so that a machine
that slows down over time does not favour one of them. Only containers named cmp-* are created and removed.

The numbers compare versions with each other. They are not comparable with the Kaggle results: other machine.
"""
import argparse
import csv
import json
import os
import secrets
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# key, commit, backends, what the version adds to the one before
MILESTONES = (
    ("baseline", "60864d7", 1, "Code Phase 1"),
    ("cache1", "c55f5d8", 1, "Cache sản phẩm trong bộ nhớ"),
    ("atomic", "a75256d", 1, "Trừ kho bằng một câu UPDATE"),
    ("cache2", "6464af5", 1, "Chỉ xóa cache của sản phẩm vừa đổi"),
    ("bulkhead", "88c1262", 1, "Giới hạn số lần băm mật khẩu cùng lúc"),
    ("idempotency", "7643acf", 1, "Chống trùng đơn (Idempotency-Key)"),
    ("redis", "49cddf7", 1, "Redis dùng chung, thu hồi token, giới hạn đăng nhập"),
    ("search", "986376f", 1, "Tối ưu tìm đơn, lịch sử trạng thái, circuit breaker"),
    ("observability", "1c23515", 1, "Giám sát, giới hạn chờ database, Flash Sale"),
    ("limits", "98dccc7", 1, "Giới hạn mua, tính giá một chỗ, Turnstile (tắt khi đo)"),
    ("final", "20b19d7", 1, "Cache Flash Sale, rút gọn số đo"),
    ("final_x2", "20b19d7", 2, "Thêm backend thứ hai (thêm 2 CPU)"),
)
NET, PREFIX, PORT = "cmp-net", "cmp-", 18999
API_CPUS, DB_CPUS, LOAD_CPUS = ("0-1", "2-3"), "4-5", "6-9"
STORE_LABELS = {"GET /api/products": "list", "GET /api/products/{id}": "detail", "GET /api/orders/me": "my_orders",
                "POST /api/orders": "order", "POST /api/auth/login": "login", "Aggregated": "all",
                "POST /api/orders (hotspot)": "hotspot"}
NGINX = """events { worker_connections 4096; }
http { access_log off; upstream api { server cmp-api-1:8080; server cmp-api-2:8080; keepalive 64; }
  server { listen 8080; location / { proxy_pass http://api; proxy_http_version 1.1; proxy_set_header Connection ""; } } }
"""


def sh(*command, check=True, **kwargs):
    result = subprocess.run([str(part) for part in command], capture_output=True, text=True, encoding="utf-8",
                            errors="replace", **kwargs)
    if check and result.returncode:
        raise RuntimeError(f"{' '.join(map(str, command))[:200]}\n{result.stdout[-800:]}\n{result.stderr[-800:]}")
    return result.stdout.strip()


def docker(*command, **kwargs):
    return sh("docker", *command, **kwargs)


def build(work, commit):
    """The JAR of a commit, built once in a throwaway checkout."""
    jar = work / "jars" / f"{commit}.jar"
    if jar.exists():
        return
    jar.parent.mkdir(exist_ok=True)
    tree = work / f"src-{commit}"
    sh("git", "worktree", "add", "--detach", tree, commit, cwd=ROOT)
    try:
        mvnw = [str(tree / "mvnw.cmd")] if os.name == "nt" else ["bash", "./mvnw"]
        sh(*mvnw, "-q", "-B", "-Dmaven.test.skip=true", "package", cwd=tree)
        built = [item for item in (tree / "target").glob("single-store-service-*.jar")]
        jar.write_bytes(built[0].read_bytes())
    finally:
        sh("git", "worktree", "remove", "--force", tree, cwd=ROOT)


def cleanup():
    names = [name for name in docker("ps", "-a", "--format", "{{.Names}}").split() if name.startswith(PREFIX)]
    if names:
        docker("rm", "-f", "-v", *names)


class Stack:
    def __init__(self, work, commit, backends):
        self.work, self.backends = work, backends
        self.root, self.admin = secrets.token_hex(12), "Aa1!" + secrets.token_hex(10)
        cleanup()
        docker("run", "-d", "--name", "cmp-mysql", "--network", NET, "--cpuset-cpus", DB_CPUS, "-m", "1200m",
               "-e", f"MYSQL_ROOT_PASSWORD={self.root}", "-e", "MYSQL_DATABASE=single_store_team", "mysql:8.4")
        docker("run", "-d", "--name", "cmp-redis", "--network", NET, "--cpuset-cpus", DB_CPUS, "redis:7-alpine",
               "redis-server", "--maxmemory", "128mb", "--maxmemory-policy", "allkeys-lru")
        # The first start of the image runs a temporary server without TCP; only the real one answers here.
        self.wait(lambda: docker("exec", "-e", f"MYSQL_PWD={self.root}", "cmp-mysql", "mysql", "-h127.0.0.1",
                                 "--protocol=tcp", "-uroot", "-e", "SELECT 1"), 120)
        env = {"SPRING_PROFILES_ACTIVE": "mysql", "SERVER_PORT": 8080,
               "DB_URL": "jdbc:mysql://cmp-mysql:3306/single_store_team?useSSL=false&allowPublicKeyRetrieval=true"
                         "&serverTimezone=UTC",
               "DB_USERNAME": "root", "DB_PASSWORD": self.root, "JWT_SECRET": secrets.token_hex(48),
               "JWT_EXPIRATION_MS": 86400000, "SPRING_JPA_HIBERNATE_DDL_AUTO": "validate",
               "BOOTSTRAP_ADMIN_EMAIL": "admin@cmp.test", "BOOTSTRAP_ADMIN_PASSWORD": self.admin,
               "REDIS_ENABLED": "true", "REDIS_HOST": "cmp-redis", "REDIS_PORT": 6379,
               # Same switches as the Kaggle runner: one machine plays hundreds of customers.
               "AUTH_RATE_LIMIT_ENABLED": "false", "ORDER_MAX_PENDING": 1000000,
               "FLASH_SALE_MAX_PER_CUSTOMER": 1000000}
        self.startup_seconds = None
        for index in range(1, backends + 1):
            started = time.monotonic()
            publish = ["-p", f"127.0.0.1:{PORT}:8080"] if backends == 1 else []
            docker("run", "-d", "--name", f"cmp-api-{index}", "--network", NET, "--cpuset-cpus", API_CPUS[index - 1],
                   "-m", "1g", *publish, *[part for key, value in env.items() for part in ("-e", f"{key}={value}")],
                   "-v", f"{work / 'jars' / (commit + '.jar')}:/app.jar:ro", "eclipse-temurin:21-jre-alpine",
                   "java", "-XX:MaxRAMPercentage=60", "-jar", "/app.jar")
            self.wait(lambda: docker("exec", f"cmp-api-{index}", "wget", "-q", "-O", "/dev/null",
                                     "http://127.0.0.1:8080/api/products"), 150)
            self.startup_seconds = self.startup_seconds or round(time.monotonic() - started, 1)
        if backends > 1:
            (work / "nginx.conf").write_text(NGINX)
            docker("run", "-d", "--name", "cmp-web", "--network", NET, "--cpuset-cpus", DB_CPUS,
                   "-p", f"127.0.0.1:{PORT}:8080", "-v", f"{work / 'nginx.conf'}:/etc/nginx/nginx.conf:ro",
                   "nginx:1.27-alpine")
        self.host = "http://cmp-web:8080" if backends > 1 else "http://cmp-api-1:8080"
        self.wait(lambda: self.call("GET", "/api/products"), 30)

    @staticmethod
    def wait(ready, seconds):
        deadline = time.monotonic() + seconds
        while True:
            try:
                return ready()
            except (RuntimeError, OSError):
                if time.monotonic() > deadline:
                    raise
                time.sleep(1)

    def call(self, method, path, body=None, token=None):
        headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
        request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method, headers=headers,
                                         data=None if body is None else json.dumps(body).encode())
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)

    def sql(self, statement):
        return docker("exec", "-i", "-e", f"MYSQL_PWD={self.root}", "cmp-mysql", "mysql", "-N", "-uroot",
                      "single_store_team", input=statement)

    def login(self, email, password):
        for attempt in range(20):
            try:
                return self.call("POST", "/api/auth/login", {"email": email, "password": password})["accessToken"]
            except urllib.error.HTTPError as error:
                if error.code != 503 or attempt == 19:    # the bulkhead of later versions
                    raise
                time.sleep(0.2)

    def prepare(self, users):
        """Customers share one password hash, so only the logins cost BCrypt; each has a product of their own."""
        self.admin_token = self.login("admin@cmp.test", self.admin)
        password = "LoadCustomer@123"
        self.call("POST", "/api/auth/register", {"fullName": "Load", "email": "load-0@cmp.test", "password": password})
        self.sql("SET SESSION cte_max_recursion_depth=10000; INSERT INTO users(email,password_hash,full_name,role,status) "
                 f"WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<{users - 1}) "
                 "SELECT CONCAT('load-',i,'@cmp.test'), u.password_hash, 'Load', u.role, u.status "
                 "FROM n JOIN users u ON u.email='load-0@cmp.test';")
        public = [item["id"] for item in self.call("GET", "/api/products?page=0&size=20")["items"]]

        def customer(index):
            email = f"load-{index}@cmp.test"
            return {"email": email, "password": password, "token": self.login(email, password),
                    "product_id": self.product(f"LOAD-{index}", 100000), "public_product_ids": public}
        with ThreadPoolExecutor(4) as pool:
            return list(pool.map(customer, range(users)))

    def product(self, sku, stock):
        return self.call("POST", "/api/products", {"sku": sku, "name": f"Sản phẩm {sku}", "description": "",
                                                   "price": 1000, "stockQuantity": stock}, self.admin_token)["id"]

    def cpu_seconds(self, name):
        return int(docker("exec", name, "cat", "/sys/fs/cgroup/cpu.stat").split()[1]) / 1e6

    def counters(self):
        apis = [f"cmp-api-{index}" for index in range(1, self.backends + 1)]
        return {"api_cpu": sum(map(self.cpu_seconds, apis)), "db_cpu": self.cpu_seconds("cmp-mysql"),
                "statements": int(self.sql("SHOW GLOBAL STATUS LIKE 'Questions'").split()[1])}

    def load(self, out, phase, locustfile, users, seconds, fixtures):
        (self.work / "fixtures.json").write_text(json.dumps(fixtures[:users]), encoding="utf-8")
        before, started = self.counters(), time.monotonic()
        # Exit code 1 only means that some requests failed; those are in the CSV.
        docker("run", "--rm", "--name", "cmp-locust", "--network", NET, "--cpuset-cpus", LOAD_CPUS,
               "-v", f"{ROOT / 'performance'}:/load:ro", "-v", f"{self.work}:/work", "-e",
               "LOAD_FIXTURES_PATH=/work/fixtures.json", "locustio/locust:2.32.4", "-f", f"/load/{locustfile}",
               "--headless", "--host", self.host, "-u", users, "-r", 100, "-t", f"{seconds}s", "--reset-stats",
               "--csv", f"/work/{out.name}/{phase}", "--only-summary", check=False)
        elapsed, after = time.monotonic() - started, self.counters()
        with (out / f"{phase}_stats.csv").open(encoding="utf-8", newline="") as stream:
            rows = {STORE_LABELS[row["Name"]]: row for row in csv.DictReader(stream) if row["Name"] in STORE_LABELS}
        total = rows["all"]
        # CPU and SQL are counted over the whole run, requests of the ramp included: scale by the measured rate.
        requests = float(total["Requests/s"]) * (elapsed - 3)
        result = {"rps": round(float(total["Requests/s"]), 1), "requests": int(total["Request Count"]),
                  "failed_percent": round(100 * int(total["Failure Count"]) / max(1, int(total["Request Count"])), 2),
                  "api_cpu_percent": round(100 * (after["api_cpu"] - before["api_cpu"]) / elapsed),
                  "db_cpu_percent": round(100 * (after["db_cpu"] - before["db_cpu"]) / elapsed),
                  "api_cpu_ms_per_request": round(1000 * (after["api_cpu"] - before["api_cpu"]) / requests, 2),
                  "statements_per_request": round((after["statements"] - before["statements"]) / requests, 2)}
        for label, row in rows.items():
            if label != "hotspot":
                result[label] = {"p50": int(row["50%"]), "p95": int(row["95%"]), "p99": int(row["99%"]),
                                 "failed": int(row["Failure Count"])}
        return result


def run_one(work, out, milestone, args):
    key, commit, backends, _ = milestone
    stack = Stack(work, commit, backends)
    users = max(*args.users, args.hot_users)
    fixtures = stack.prepare(users)
    stack.load(out, "warmup", "locustfile.py", min(args.users), args.warmup, fixtures)
    result = {"key": key, "commit": commit, "startup_seconds": stack.startup_seconds, "stress": {}}
    for count in args.users:
        result["stress"][str(count)] = stack.load(out, f"stress_{count}", "locustfile.py", count, args.seconds, fixtures)
    hot = stack.product("HOT", 1000000)
    fixtures = [{**fixture, "product_id": hot} for fixture in fixtures]
    result["hotspot"] = stack.load(out, "hotspot", "locustfile_hotspot.py", args.hot_users, args.hot_seconds, fixtures)
    time.sleep(2)
    # Orders still queued when Locust stopped are committed by now; one statement sees one state.
    wrong = stack.sql("SELECT COUNT(*) FROM products p WHERE p.stock_quantity <> (SELECT COALESCE(SUM(quantity_change),0) "
                      "FROM inventory_movements m WHERE m.product_id=p.id) OR p.stock_quantity < 0;")
    unpaid = stack.sql("SELECT 1000000 - p.stock_quantity - (SELECT COALESCE(SUM(quantity),0) FROM order_items i "
                       f"WHERE i.product_id=p.id) FROM products p WHERE p.id={hot};")
    result["stock_mismatches"] = int(wrong) + abs(int(unpaid))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path, required=True, help="folder for JARs and raw output")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--users", type=int, nargs="+", default=[300, 600])
    parser.add_argument("--hot-users", type=int, default=50)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--seconds", type=int, default=40)
    parser.add_argument("--hot-seconds", type=int, default=25)
    parser.add_argument("--only", help="comma-separated keys")
    parser.add_argument("--build-only", action="store_true")
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    chosen = [item for item in MILESTONES if not args.only or item[0] in args.only.split(",")]
    for _, commit, _, _ in chosen:
        build(work, commit)
        print("built", commit, flush=True)
    if args.build_only:
        return
    docker("network", "create", NET, check=False)
    runs_file = work / "runs.jsonl"
    try:
        for number in range(1, args.rounds + 1):
            for milestone in chosen if number % 2 else chosen[::-1]:
                out = work / f"{milestone[0]}_{number}"
                out.mkdir(exist_ok=True)
                started = time.monotonic()
                try:
                    result = {"round": number, **run_one(work, out, milestone, args)}
                except (RuntimeError, OSError, KeyError) as error:
                    result = {"round": number, "key": milestone[0], "commit": milestone[1], "error": str(error)[-600:]}
                with runs_file.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(result) + "\n")
                print(f"{time.monotonic() - started:.0f}s", json.dumps(result), flush=True)
    finally:
        cleanup()
        docker("network", "rm", NET, check=False)


if __name__ == "__main__":
    sys.exit(main())
