"""Scenario "milestones" of kaggle_run.py: the same load on the code after each improvement, in one Kaggle session.

One session is one machine, so the versions can be compared with each other; two sessions give a second opinion
(MILESTONE_ORDER=reverse runs the versions backwards, so a machine that slows down does not favour the early ones).
Every version gets an empty database, a fresh Redis and the workloads of the other scenarios. Differences under 10%
count as no change (docs/so-do-va-ke-hoach.md, section 6). Results: milestones.json and MILESTONES.md.
"""
import csv
import json
import os
import secrets
import statistics
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import kaggle_run as runner

# key, commit, what it adds to the version before
MILESTONES = (
    ("baseline", "60864d7", "Code Phase 1"),
    ("cache1", "c55f5d8", "Cache sản phẩm trong bộ nhớ"),
    ("atomic", "a75256d", "Trừ kho bằng một câu UPDATE"),
    ("cache2", "6464af5", "Chỉ xóa cache của sản phẩm vừa đổi"),
    ("bulkhead", "88c1262", "Giới hạn số lần băm mật khẩu cùng lúc"),
    ("idempotency", "7643acf", "Chống trùng đơn (Idempotency-Key)"),
    ("redis", "49cddf7", "Redis dùng chung, thu hồi token, giới hạn đăng nhập"),
    ("search", "986376f", "Tối ưu tìm đơn, lịch sử trạng thái, circuit breaker"),
    ("observability", "1c23515", "Giám sát, giới hạn chờ database, Flash Sale"),
    ("limits", "98dccc7", "Giới hạn mua, tính giá một chỗ, Turnstile (tắt khi đo)"),
    ("final", "20b19d7", "Cache Flash Sale, rút gọn số đo"),
)
PHASES = (("warmup", 100, 30), ("stress_400", 400, 75), ("stress_500", 500, 75), ("hotspot_50", 50, 45))
SMOKE_PHASES = (("warmup", 5, 10), ("stress_400", 20, 20), ("stress_500", 20, 20), ("hotspot_50", 5, 15))
LABELS = {"GET /api/products": "list", "GET /api/products/{id}": "detail", "GET /api/orders/me": "my_orders",
          "POST /api/orders": "order", "POST /api/auth/login": "login", "POST /api/orders (hotspot)": "hotspot",
          "Aggregated": "all"}
PASSWORD = "LoadCustomer@123"
DATABASE = "single_store_team"


def build(commit, folder):
    jar = folder / f"{commit}.jar"
    tree = folder / f"src-{commit}"
    runner.run(["git", "worktree", "add", "--detach", str(tree), commit])
    subprocess.run(["bash", "./mvnw", "-q", "-B", "-Dmaven.test.skip=true", "package"], cwd=tree, check=True)
    next(item for item in (tree / "target").glob("single-store-service-*.jar")).rename(jar)
    runner.run(["git", "worktree", "remove", "--force", str(tree)])
    return jar


def cpu_seconds(pid):
    fields = open(f"/proc/{pid}/stat", encoding="utf-8").read().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def get(path, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with urllib.request.urlopen(urllib.request.Request(runner.HOST + path, headers=headers), timeout=30) as response:
        return json.load(response)


def login(email, password):
    for attempt in range(60):
        try:
            return runner.api_post("/api/auth/login", {"email": email, "password": password})["accessToken"]
        except RuntimeError as error:
            if "503" not in str(error) or attempt == 59:    # later versions refuse logins while BCrypt is busy
                raise
            time.sleep(0.2)


def product(sku, stock, token):
    return runner.api_post("/api/products", {"sku": sku, "name": f"Sản phẩm {sku}", "description": "", "price": 1000,
                                             "stockQuantity": stock}, expected=201, token=token)["id"]


def customers(count, admin_token):
    """All customers share one password hash, so preparing them costs one login each and no registration."""
    runner.api_post("/api/auth/register", {"fullName": "Load", "email": "load-0@example.com", "password": PASSWORD},
                    expected=201)
    runner.mysql(f"USE {DATABASE}; SET SESSION cte_max_recursion_depth=10000; "
                 "INSERT INTO users(email,password_hash,full_name,role,status) "
                 f"WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<{count - 1}) "
                 "SELECT CONCAT('load-',i,'@example.com'), u.password_hash, 'Load', u.role, u.status "
                 "FROM n JOIN users u ON u.email='load-0@example.com'")
    public = [item["id"] for item in get("/api/products?page=0&size=20")["items"]]

    def customer(index):
        email = f"load-{index}@example.com"
        return {"email": email, "password": PASSWORD, "token": login(email, PASSWORD),
                "product_id": product(f"LOAD-{index}", 100000, admin_token), "public_product_ids": public}
    with ThreadPoolExecutor(3) as pool:
        return list(pool.map(customer, range(count)))


def questions():
    return int(runner.mysql("SHOW GLOBAL STATUS LIKE 'Questions'").split()[1])


def load(run_dir, name, phase, users, seconds, fixtures, process, mysqld):
    hot = phase.startswith("hotspot")
    before = cpu_seconds(process.pid), cpu_seconds(mysqld), questions()
    runner.run_locust(run_dir, name, users, seconds, "performance/locustfile_hotspot.py" if hot
                      else "performance/locustfile.py", fixtures[:users], process, {})
    after = cpu_seconds(process.pid), cpu_seconds(mysqld), questions()
    with (run_dir / f"{name}_stats.csv").open(encoding="utf-8", newline="") as stream:
        rows = {LABELS[row["Name"]]: row for row in csv.DictReader(stream) if row["Name"] in LABELS}
    requests = max(1, int(rows["all"]["Request Count"]))
    failures = int(rows["all"]["Failure Count"])
    result = {"rps": round(float(rows["all"]["Requests/s"]), 1), "requests": requests,
              "failed_percent": round(100 * failures / requests, 2),
              "ok_per_second": round(float(rows["all"]["Requests/s"]) * (1 - failures / requests), 1),
              "api_cpu_ms_per_request": round(1000 * (after[0] - before[0]) / requests, 2),
              "db_cpu_ms_per_request": round(1000 * (after[1] - before[1]) / requests, 2),
              "statements_per_request": round((after[2] - before[2]) / requests, 2)}
    for label, row in rows.items():
        result[label] = {"p50": int(float(row["50%"])), "p95": int(float(row["95%"])), "p99": int(float(row["99%"])),
                         "failed": int(row["Failure Count"])}
    return result


def probe(path, token=None, count=100):
    """One caller, one request after the other: the cost of a page without any queue."""
    times = []
    before = questions()
    for _ in range(count):
        started = time.perf_counter()
        get(path, token)
        times.append(1000 * (time.perf_counter() - started))
    times.sort()
    return {"p50": round(statistics.median(times), 1), "p95": round(times[int(count * 0.95) - 1], 1),
            "statements_per_request": round((questions() - before) / count, 2)}


def flash_sales(admin_token):
    now = datetime.now(timezone.utc)
    for index in range(5):
        runner.api_post("/api/admin/flash-sales", {
            "productId": product(f"FLASH-{index}", 1000, admin_token), "salePrice": 800, "quota": 100,
            "startsAt": (now - timedelta(minutes=1)).isoformat(), "endsAt": (now + timedelta(hours=2)).isoformat(),
        }, expected=201, token=admin_token)


def measure(run_dir, key, jar, database_password, phases):
    runner.mysql(f"DROP DATABASE IF EXISTS {DATABASE}; "
                 f"CREATE DATABASE {DATABASE} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    subprocess.run(["redis-cli", "FLUSHALL"], check=True, stdout=subprocess.DEVNULL)
    admin, admin_password = "load-admin@example.com", "Aa1!" + secrets.token_urlsafe(16)
    env = {**os.environ, "SPRING_PROFILES_ACTIVE": "mysql", "SERVER_PORT": "18080", "DB_URL": runner.database_url(3306),
           "DB_USERNAME": "load_user", "DB_PASSWORD": database_password, "SPRING_JPA_HIBERNATE_DDL_AUTO": "validate",
           "BOOTSTRAP_ADMIN_EMAIL": admin, "BOOTSTRAP_ADMIN_PASSWORD": admin_password,
           "JWT_SECRET": secrets.token_hex(48), "JWT_EXPIRATION_MS": "86400000",
           "REDIS_ENABLED": "true", "REDIS_HOST": "127.0.0.1", "REDIS_PORT": "6379",
           # As in start_api(): one machine plays hundreds of customers.
           "AUTH_RATE_LIMIT_ENABLED": "false", "ORDER_MAX_PENDING": "1000000", "FLASH_SALE_MAX_PER_CUSTOMER": "1000000"}
    started = time.monotonic()
    process, log = runner.launch_api(run_dir, jar, env, f"{key}_api.log")
    try:
        result = {"startup_seconds": round(time.monotonic() - started, 1), "phases": {}}
        mysqld = int(subprocess.check_output(["pidof", "mysqld"], text=True).split()[0])
        admin_token = login(admin, admin_password)
        fixtures = customers(max(users for _, users, _ in phases), admin_token)
        for phase, users, seconds in phases:
            if phase.startswith("hotspot"):
                hot = product("HOT", 1000000, admin_token)
                fixtures = [{**fixture, "product_id": hot} for fixture in fixtures]
            result["phases"][phase] = load(run_dir, f"{key}_{phase}", phase, users, seconds, fixtures, process, mysqld)
        runner.wait_for_orders_to_settle(hot)
        # Every order placed above is in the table now: the admin list has thousands of rows to page through.
        result["orders"] = int(runner.mysql(f"SELECT COUNT(*) FROM {DATABASE}.orders"))
        result["admin_orders"] = probe("/api/admin/orders?page=0&size=20", admin_token)
        try:
            flash_sales(admin_token)
            result["flash_list"] = probe("/api/flash-sales")
        except (RuntimeError, urllib.error.HTTPError):
            result["flash_list"] = None    # versions before Flash Sale
        result["stock_mismatches"] = int(runner.mysql(
            f"SELECT COUNT(*) FROM {DATABASE}.products p WHERE p.stock_quantity < 0 OR p.stock_quantity <> "
            f"(SELECT COALESCE(SUM(m.quantity_change),0) FROM {DATABASE}.inventory_movements m WHERE m.product_id=p.id)"))
        return result
    finally:
        runner.stop_process(process)
        log.close()


def report(results, metadata):
    def cell(result, *path):
        for part in path:
            result = result.get(part) if isinstance(result, dict) else None
        return "–" if result is None else f"{result:g}" if isinstance(result, float) else str(result)
    names = {key: text for key, _, text in MILESTONES}
    lines = ["# So sánh từng cải tiến trong một session Kaggle", "",
             f"- Bắt đầu: {metadata['started_at_utc']}; {metadata['cpu_count']} CPU, {metadata['memory_gb']} GB RAM; "
             f"thứ tự: {metadata['order']}", "- Chênh dưới 10% coi như không đổi.", ""]
    columns = (("Mốc", "Thêm gì", "Khởi động (s)", "Request thành công/s", "p95 danh sách", "p95 đơn của tôi", "p95 đặt hàng",
                "p95 đăng nhập", "Lỗi %", "CPU API ms/request", "SQL/request"),
               ("Mốc", "Request thành công/s", "p50 chung", "p95 danh sách", "p95 đặt hàng", "p95 đăng nhập", "Lỗi %"),
               ("Mốc", "Đơn/s, 50 người mua 1 SKU", "p95 (ms)", "Lỗi %", "CPU DB ms/đơn", "Trang đơn admin p50 (ms)", "SQL/trang",
                "Flash Sale p50 (ms)", "SQL/lần", "Kho lệch"))
    for title, head in zip(("400 user", "500 user", "Mua dồn một sản phẩm và các trang riêng"), columns):
        lines += [f"## {title}", "", "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
        for key, result in results.items():
            if "error" in result:
                lines.append(f"| {key} | lỗi: {result['error'][:120].replace('|', '/').splitlines()[0]} |")
                continue
            s4, s5, hot = (result["phases"][name] for name in ("stress_400", "stress_500", "hotspot_50"))
            if head is columns[0]:
                row = [key, names[key], cell(result, "startup_seconds"), cell(s4, "ok_per_second"), cell(s4, "list", "p95"),
                       cell(s4, "my_orders", "p95"), cell(s4, "order", "p95"), cell(s4, "login", "p95"),
                       cell(s4, "failed_percent"), cell(s4, "api_cpu_ms_per_request"), cell(s4, "statements_per_request")]
            elif head is columns[1]:
                row = [key, cell(s5, "ok_per_second"), cell(s5, "all", "p50"), cell(s5, "list", "p95"),
                       cell(s5, "order", "p95"), cell(s5, "login", "p95"), cell(s5, "failed_percent")]
            else:
                row = [key, cell(hot, "ok_per_second"), cell(hot, "all", "p95"), cell(hot, "failed_percent"),
                       cell(hot, "db_cpu_ms_per_request"), cell(result, "admin_orders", "p50"),
                       cell(result, "admin_orders", "statements_per_request"), cell(result, "flash_list", "p50"),
                       cell(result, "flash_list", "statements_per_request"), cell(result, "stock_mismatches")]
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")
    return "\n".join(lines)


def run_all(run_dir, database_password):
    smoke = os.environ.get("LOAD_SMOKE_ONLY") == "1"
    reverse = os.environ.get("MILESTONE_ORDER") == "reverse"
    runner.run(["apt-get", "install", "-y", "redis-server"], env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})
    subprocess.Popen(["redis-server", "--save", "", "--maxmemory", "256mb", "--maxmemory-policy", "allkeys-lru"],
                     stdout=subprocess.DEVNULL)
    jars = Path("/tmp/milestone_jars")    # not in /kaggle/working: a gigabyte nobody wants to download
    jars.mkdir()
    chosen = [MILESTONES[0], MILESTONES[-1]] if smoke else list(MILESTONES)
    built = {key: build(commit, jars) for key, commit, _ in chosen}
    metadata = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "order": "reverse" if reverse else "forward",
                "cpu_count": os.cpu_count(), "memory_gb": runner.memory_gb()}
    results = {}
    for key, _, _ in reversed(chosen) if reverse else chosen:
        try:
            results[key] = measure(run_dir, key, built[key], database_password, SMOKE_PHASES if smoke else PHASES)
        except Exception as error:    # one version that fails must not cost the others their results
            results[key] = {"error": f"{type(error).__name__}: {error}"}
        print(key, json.dumps(results[key]), flush=True)
        ordered = {name: results[name] for name, _, _ in MILESTONES if name in results}
        (run_dir / "milestones.json").write_text(json.dumps({**metadata, "results": ordered}, indent=2), encoding="utf-8")
        text = report(ordered, metadata)
        (run_dir / "MILESTONES.md").write_text(text, encoding="utf-8")
        (run_dir / "REPORT.md").write_text(text, encoding="utf-8")
    print(text, flush=True)
