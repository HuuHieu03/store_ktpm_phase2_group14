"""Run a reproducible Single Store Team load test inside a fresh Kaggle CPU notebook.

This deliberately refuses to run outside Kaggle or against an existing schema.
It starts MySQL and the Spring Boot JAR directly; Docker is not required there.
"""

import base64
import csv
import json
import os
import platform
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import obs_metrics
import obs_report
from report import build_report


REPO = Path(__file__).resolve().parent.parent
WORKING = Path("/kaggle/working")
HOST = "http://127.0.0.1:18080"
PHASES = (
    ("smoke", 5, 60),
    ("baseline", 10, 60),
    ("main", 30, 90),
    ("high", 60, 90),
    ("stress_100", 100, 90),
    ("stress_150", 150, 90),
    ("stress_200", 200, 90),
    ("stress_250", 250, 90),
    ("stress_300", 300, 90),
    ("stress_400", 400, 90),
    ("stress_500", 500, 90),
)
# Looks for the breaking point above the 500 users of "stress". After the peak (or after the first level where 40% of
# the requests fail) the load drops to 300 users again on the same API process: does it recover without a restart?
STRESS_1000_PHASES = (
    ("smoke", 5, 60),
    ("stress_300", 300, 90),
    ("stress_400", 400, 90),
    ("stress_450", 450, 90),
    ("stress_500", 500, 90),
    ("stress_600", 600, 90),
    ("stress_700", 700, 90),
    ("stress_800", 800, 90),
    ("stress_900", 900, 90),
    ("stress_1000", 1000, 90),
    ("recover_300", 300, 90),
)
STRESS_SCENARIOS = ("stress", "stress_1000")
# Every user buys the same SKU without think time; a fresh hot SKU is created per phase.
HOTSPOT_PHASES = (
    ("hotspot_10", 10, 60),
    ("hotspot_50", 50, 60),
    ("hotspot_100", 100, 90),
    ("hotspot_200", 200, 90),
    ("oversell_100", 100, 60),
)
HOT_STOCK = {"oversell_100": 300}
DEFAULT_HOT_STOCK = 1_000_000
SOAK_PHASES = (
    ("soak_300", 300, 1800),
)
# CONC-03 / L5: every order is followed by a second request with the same Idempotency-Key.
# "nokey" sends no header, i.e. the behaviour of main / of a client that ignores the ADR: the baseline.
RETRY_PHASES = (
    ("retry_nokey_50", 50, 90),
    ("retry_key_50", 50, 90),
)
RETRY_FIRST_NAME = "POST /api/orders (first)"
# OBS-01 / AC-14: cost of monitoring. Off and on alternate in one session (ABAB) so drift between Kaggle machines
# does not enter the comparison; the API restarts before each phase with APP_METRICS_ENABLED from the phase name.
OBS_PHASES = (
    ("obs_off_1", 200, 90),
    ("obs_on_1", 200, 90),
    ("obs_off_2", 200, 90),
    ("obs_on_2", 200, 90),
)
OBS_HOTSPOT_PHASES = (
    ("obshot_off_1", 100, 60),
    ("obshot_on_1", 100, 60),
    ("obshot_off_2", 100, 60),
    ("obshot_on_2", 100, 60),
)
# INFRA-01: how long a request waits for a pool connection (Hikari connectionTimeout, ms) before it is refused.
# Phase name: dbwait_<timeout ms>_<users>_<round>. 30000 is today's default. Rounds mirror each other so drift
# within the session does not favour one value; the API restarts before each phase.
DB_WAIT_PHASES = (
    ("dbwait_30000_100_1", 100, 60),
    ("dbwait_3000_100_1", 100, 60),
    ("dbwait_5000_100_1", 100, 60),
    ("dbwait_5000_100_2", 100, 60),
    ("dbwait_3000_100_2", 100, 60),
    ("dbwait_30000_100_2", 100, 60),
    ("dbwait_30000_200_1", 200, 60),
    ("dbwait_3000_200_1", 200, 60),
    ("dbwait_5000_200_1", 200, 60),
)
# Rule fixed before measuring: 3 s, unless at 100 users it refuses more than 5% while 5 s refuses less than 1%.
DB_WAIT_MAX_REFUSED_3S = 5.0
DB_WAIT_MAX_REFUSED_5S = 1.0
# INFRA-01, AC-6 and AC-7: all limits, order deadline included, before (no limits, 30 s pool wait) against after (the shipped values).
# "mix" is the mixed workload, "hot" one shared SKU. Order before/after/after/before, so drift hits both alike.
DB_TIMEOUT_PHASES = (
    ("mix_before_1", 200, 60),
    ("mix_after_1", 200, 60),
    ("mix_after_2", 200, 60),
    ("mix_before_2", 200, 60),
    ("hot_before_1", 100, 60),
    ("hot_after_1", 100, 60),
    ("hot_after_2", 100, 60),
    ("hot_before_2", 100, 60),
)
DB_LIMITS_BEFORE = {"DB_POOL_WAIT_MS": "30000", "DB_CONNECT_TIMEOUT_MS": "0", "DB_SOCKET_TIMEOUT_MS": "0",
                    "ORDER_PLACEMENT_TIMEOUT": "10s", "SPRING_DATASOURCE_HIKARI_VALIDATIONTIMEOUT": "5000"}
DB_LIMITS_MAX_CHANGE_PERCENT = 10.0
# L9: MySQL master–slave. A second mysqld (the replica) runs in the same session on REPLICA_PORT.
REPLICATION_PHASES = (
    ("repl_mixed_100", 100, 90),     # mixed 60/15/10/10/5 workload: replication lag + checksums
    ("repl_hotspot_100", 100, 60),   # write burst on one SKU: lag + stock integrity on both servers
    ("backup_off_30", 30, 60),       # reference for the next phase
    ("backup_on_30", 30, 60),        # same load while mysqldump runs on the replica again and again
    ("failover_30", 30, 120),        # orders keep coming; the primary is killed mid-phase
)
REPLICATION_SMOKE = {"users": 10, "seconds": 25, "failover_seconds": 45, "kill_after": 15}
FAILOVER_KILL_AFTER = 40
# Spec L9 part 2: catalog reads from the replica. Each pair runs the same load with the read replica off and on;
# the API is restarted to switch. Order keeps every off/on pair adjacent and needs three restarts.
READ_REPLICA_PHASES = (
    ("mixed_off_100", 100, 90, False),      # AC-9: where catalog SELECTs run, CPU per mysqld, p95
    ("mixed_on_100", 100, 90, True),
    ("degraded_on_30", 30, 90, True),       # AC-7: primary killed at 30 s, back at 60 s; catalog success rate
    ("degraded_off_30", 30, 90, False),
    ("busy_off_30", 30, 90, False),         # AC-10: primary pinned to one core and busy with searches
    ("busy_on_30", 30, 90, True),
)
READ_REPLICA_SMOKE = {"users": 10, "seconds": 30, "outage": (10, 20), "seed_products": 5000}
DEGRADED_OUTAGE = (30, 60)                  # seconds into the phase: kill the primary, start it again
BUSY_SEED_PRODUCTS = 50000
BUSY_SEARCHERS, BUSY_BUYERS = 20, 10
SEED_WORDS = ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet",
              "kilo", "lima", "mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango")
SCENARIOS = {
    "stress": {"locustfile": "performance/locustfile.py", "phases": PHASES},
    "stress_1000": {"locustfile": "performance/locustfile.py", "phases": STRESS_1000_PHASES},
    "hotspot": {"locustfile": "performance/locustfile_hotspot.py", "phases": HOTSPOT_PHASES},
    "soak": {"locustfile": "performance/locustfile.py", "phases": SOAK_PHASES},
    "retry": {"locustfile": "performance/locustfile_retry.py", "phases": RETRY_PHASES},
    "obs": {"locustfile": "performance/locustfile.py", "phases": OBS_PHASES},
    "obs_hotspot": {"locustfile": "performance/locustfile_hotspot.py", "phases": OBS_HOTSPOT_PHASES},
    "db_wait": {"locustfile": "performance/locustfile_hotspot.py", "phases": DB_WAIT_PHASES},
    # `hot_` phases use the hotspot locustfile, see phase_locustfile().
    "db_timeouts": {"locustfile": "performance/locustfile.py", "phases": DB_TIMEOUT_PHASES},
    # Runs through run_replication(), not run_phases(): several locustfiles plus backup and failover steps.
    "replication": {"locustfile": "performance/locustfile.py", "phases": REPLICATION_PHASES},
    # Runs through run_read_replica(): restarts the API to switch the read replica off and on.
    "read_replica": {"locustfile": "performance/locustfile.py",
                     "phases": tuple(phase[:3] for phase in READ_REPLICA_PHASES)},
    # Several versions of the code, one after the other: kaggle_milestones.py has its own phases.
    "milestones": {"locustfile": "performance/locustfile.py", "phases": ()},
}
OBS_SCENARIOS = ("obs", "obs_hotspot")
# Scenarios where every user buys one shared SKU, so stock integrity can be checked per phase.
SHARED_SKU_SCENARIOS = ("hotspot", "retry", "obs_hotspot", "db_wait")
INNODB_STATUS = ("Innodb_row_lock_waits", "Innodb_row_lock_time", "Innodb_row_lock_time_max")
INNODB_METRICS = ("lock_deadlocks", "lock_timeouts")


BUSINESS_TABLES = ("users", "products", "orders", "order_items", "cart_items", "inventory_movements",
                   "idempotency_keys", "order_status_history")
MIGRATIONS = REPO / "src/main/resources/db/migration"


def expected_flyway_versions():
    """Versions of the checked-out migrations, e.g. "1,2,3", so a new migration needs no runner change."""
    versions = sorted(int(path.name[1:].split("__", 1)[0]) for path in MIGRATIONS.glob("V*__*.sql"))
    return ",".join(str(version) for version in versions)


def run(command, **kwargs):
    print("Running:", " ".join(str(part) for part in command), flush=True)
    return subprocess.run(command, check=True, cwd=REPO, **kwargs)


def output(command):
    return subprocess.check_output(command, cwd=REPO, text=True, stderr=subprocess.STDOUT).strip()


def mysql(sql):
    return output(["mysql", "-uroot", "-N", "-e", sql])


def prepare_system():
    if not WORKING.is_dir() or getattr(os, "geteuid", lambda: -1)() != 0 or platform.system() != "Linux":
        raise RuntimeError("Only run this script as root inside a Kaggle Linux CPU notebook")
    run(["apt-get", "update", "-qq"])
    run(["apt-get", "install", "-y", "mysql-server", "openjdk-21-jdk-headless"],
        env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})
    java_home = Path("/usr/lib/jvm/java-21-openjdk-amd64")
    if not (java_home / "bin/java").exists():
        raise RuntimeError("JDK 21 not installed at expected Ubuntu path; inspect java -version")
    os.environ["JAVA_HOME"] = str(java_home)
    os.environ["PATH"] = f"{java_home / 'bin'}:{os.environ['PATH']}"
    run([sys.executable, "-m", "pip", "install", "locust==2.32.1"])
    run(["service", "mysql", "start"])


def prepare_mysql():
    version = mysql("SELECT VERSION()")
    if not version.startswith("8."):
        raise RuntimeError(f"Expected MySQL 8.x, found {version}")
    database_password = secrets.token_urlsafe(24)
    mysql("CREATE DATABASE IF NOT EXISTS single_store_team CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    existing = int(mysql("SELECT COUNT(*) FROM information_schema.tables "
                         "WHERE table_schema='single_store_team'"))
    if existing:
        raise RuntimeError("single_store_team is not empty; use a fresh Kaggle session")
    for host in ("localhost", "127.0.0.1"):
        mysql(f"CREATE USER IF NOT EXISTS 'load_user'@'{host}' IDENTIFIED BY '{database_password}'; "
              f"GRANT ALL PRIVILEGES ON single_store_team.* TO 'load_user'@'{host}'")
    return database_password, version


def database_url(port):
    return (f"jdbc:mysql://127.0.0.1:{port}/single_store_team?useUnicode=true&characterEncoding=UTF-8"
            "&serverTimezone=UTC&useSSL=false&allowPublicKeyRetrieval=true")


def launch_api(run_dir, jar, env, log_name="api.log"):
    """Start the JAR and wait until it answers; return (process, open log file)."""
    api_log = (run_dir / log_name).open("w", encoding="utf-8")
    process = subprocess.Popen([str(Path(os.environ["JAVA_HOME"]) / "bin/java"), "-jar", str(jar)],
                               cwd=REPO, env=env, stdout=api_log, stderr=subprocess.STDOUT)
    try:
        for _ in range(90):
            if process.poll() is not None:
                raise RuntimeError(f"API exited early; inspect {run_dir / log_name}")
            try:
                with urllib.request.urlopen(HOST + "/api/products", timeout=2) as response:
                    if response.status == 200:
                        return process, api_log
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                pass
            time.sleep(2)
        raise RuntimeError(f"API not ready after 180 seconds; inspect {run_dir / log_name}")
    except Exception:
        stop_process(process)
        api_log.close()
        raise


def stop_process(process, timeout=15):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def start_api(run_dir, database_password):
    """Build and start the API on the primary. Returns the process, its log, the admin credentials and what
    relaunch_api() needs to start the same build again (same JWT secret, so issued tokens stay valid)."""
    run(["bash", "./mvnw", "-B", "-Dmaven.test.skip=true", "package"])
    jars = [item for item in (REPO / "target").glob("single-store-service-*.jar")
            if not item.name.endswith(".original")]
    if len(jars) != 1:
        raise RuntimeError(f"Expected one Spring Boot JAR, found {jars}")
    admin_email = f"load-admin-{secrets.token_hex(5)}@example.com"
    admin_password = "Aa1!" + secrets.token_urlsafe(16)
    jwt_secret = base64.b64encode(secrets.token_bytes(48)).decode("ascii")
    env = {**os.environ,
           "SPRING_PROFILES_ACTIVE": "mysql", "SERVER_PORT": "18080",
           "DB_URL": database_url(3306),
           "DB_USERNAME": "load_user", "DB_PASSWORD": database_password,
           "SPRING_JPA_HIBERNATE_DDL_AUTO": "validate",
           "BOOTSTRAP_ADMIN_EMAIL": admin_email,
           "BOOTSTRAP_ADMIN_PASSWORD": admin_password,
           "JWT_SECRET": jwt_secret,
           # The runner registers/logs in hundreds of users from 127.0.0.1, which the per-IP auth rate
           # limit (20/min) would reject, and reuses tokens across phases longer than the 15-minute JWT
           # default. Both are security controls tested elsewhere, not what this benchmark measures.
           "AUTH_RATE_LIMIT_ENABLED": "false",
           # Same reason: a few hundred virtual users stand for many customers and nobody confirms their orders.
           "ORDER_MAX_PENDING": "1000000", "FLASH_SALE_MAX_PER_CUSTOMER": "1000000",
           "JWT_EXPIRATION_MS": "86400000"}
    process, api_log = launch_api(run_dir, jars[0], env)
    try:
        versions = mysql("SELECT GROUP_CONCAT(version ORDER BY installed_rank) "
                         "FROM single_store_team.flyway_schema_history WHERE success=1")
        if versions != expected_flyway_versions():
            raise RuntimeError(f"Unexpected Flyway versions: {versions}, expected {expected_flyway_versions()}")
        tables = int(mysql("SELECT COUNT(*) FROM information_schema.tables "
                           "WHERE table_schema='single_store_team' AND table_name IN "
                           f"({','.join(repr(name) for name in BUSINESS_TABLES)})"))
        if tables != len(BUSINESS_TABLES):
            raise RuntimeError(f"Expected {len(BUSINESS_TABLES)} business tables, got {tables}")
        return process, api_log, admin_email, admin_password, {"jar": jars[0], "env": env}
    except Exception:
        stop_process(process)
        api_log.close()
        raise


def restart_api(run_dir, api, relaunch, log_name, extra_env):
    """Stops the running API and starts the same build again with extra environment (obs and db_wait phases)."""
    stop_process(api["process"])
    api["log"].close()
    api["process"], api["log"] = launch_api(run_dir, relaunch["jar"], {**relaunch["env"], **extra_env}, log_name)


def memory_gb():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemTotal:"):
            return round(int(line.split()[1]) / 1024 / 1024, 2)
    return "unknown"


def api_post(path, body, expected=200, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(HOST + path, data=json.dumps(body).encode("utf-8"),
                                     headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != expected:
                raise RuntimeError(f"Setup {path}: expected {expected}, got {response.status}")
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Setup {path} returned {error.code}: "
                           f"{error.read(300).decode('utf-8', errors='replace')}") from error


def prepare_fixtures(target_count, pool, admin_token, public_product_ids):
    needed = target_count - len(pool)
    for _ in range(needed):
        suffix = uuid.uuid4().hex[:16]
        email = f"load-{suffix}@example.com"
        password = "LoadCustomer@123"
        api_post("/api/auth/register", {
            "fullName": "Load test customer", "email": email, "password": password,
        }, expected=201)
        token = api_post("/api/auth/login", {
            "email": email, "password": password,
        })["accessToken"]
        product = api_post("/api/products", {
            "sku": f"LOAD-{suffix}", "name": "Sản phẩm tải riêng",
            "description": "Chỉ dùng trong DB kiểm thử tải",
            "price": 1000, "stockQuantity": 100000,
        }, expected=201, token=admin_token)
        pool.append({"email": email, "password": password, "token": token,
                     "product_id": product["id"], "public_product_ids": public_product_ids})
    return pool[:target_count]


def prepare_hot_product(phase, initial_stock, admin_token):
    product = api_post("/api/products", {
        "sku": f"HOT-{phase}-{uuid.uuid4().hex[:8]}".upper(), "name": f"Sản phẩm nóng {phase}",
        "description": "SKU dùng chung cho kịch bản hotspot",
        "price": 1000, "stockQuantity": initial_stock,
    }, expected=201, token=admin_token)
    return product["id"]


def innodb_counters():
    names = ",".join(f"'{name}'" for name in INNODB_STATUS)
    counters = {}
    for line in mysql(f"SHOW GLOBAL STATUS WHERE Variable_name IN ({names})").splitlines():
        name, value = line.split("\t")
        counters[name] = int(value)
    metric_names = ",".join(f"'{name}'" for name in INNODB_METRICS)
    try:
        for line in mysql("SELECT NAME, COUNT FROM information_schema.INNODB_METRICS "
                          f"WHERE NAME IN ({metric_names})").splitlines():
            name, value = line.split("\t")
            counters[name] = int(value)
    except subprocess.CalledProcessError:
        pass
    return counters


def innodb_delta(before, after):
    delta = {name: after[name] - before.get(name, 0) for name in after
             if name != "Innodb_row_lock_time_max"}
    if "Innodb_row_lock_time_max" in after:
        delta["Innodb_row_lock_time_max_cumulative"] = after["Innodb_row_lock_time_max"]
    return delta


def locust_successes(run_dir, phase, name=None):
    """Successful requests of the phase: all of them, or only those with Locust name `name`."""
    with (run_dir / f"{phase}_stats.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if name is None:
        row = next(row for row in rows if row.get("Name", "").lower().startswith("aggregat"))
    else:
        row = next((row for row in rows if row.get("Name") == name), None)
        if row is None:
            return 0
    return int(float(row["Request Count"])) - int(float(row["Failure Count"]))


def db_wait_timeout_ms(phase):
    """Hikari connectionTimeout of a `dbwait_<ms>_<users>_<round>` phase."""
    return int(phase.split("_")[1])


def db_wait_result(run_dir, phase, orders_created, seconds):
    """What one connectionTimeout cost: refused orders (503 SERVICE_BUSY), any other failure, orders per second."""
    refused = other = 0
    with (run_dir / f"{phase}_failures.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if "server_error 503 SERVICE_BUSY" in row["Error"]:
                refused += int(row["Occurrences"])
            else:
                other += int(row["Occurrences"])
    total = locust_successes(run_dir, phase) + refused + other
    return {"connection_timeout_ms": db_wait_timeout_ms(phase), "requests": total, "refused_503": refused,
            "refused_percent": round(100.0 * refused / total, 2) if total else None, "other_failures": other,
            "orders_per_second": round(orders_created / seconds, 1)}


def db_wait_report(run_dir, phases):
    """Writes DB_WAIT_REPORT.md from the phase metadata and returns the chosen timeout in ms (None: not enough data)."""
    lines = ["# Chờ kết nối DB bao lâu thì báo lỗi (INFRA-01)", "",
             "Mọi user mua chung 1 SKU, không nghỉ. 30000 ms là mặc định hiện tại.", "",
             "| Pha | Chờ tối đa (ms) | User | Request | 503 | 503 (%) | Lỗi khác | Đơn/giây | Kho đúng |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    refused = {}
    for phase, item in phases.items():
        result = item.get("db_wait")
        if result is None:
            continue
        lines.append(f"| `{phase}` | {result['connection_timeout_ms']} | {item['users']} | {result['requests']} | "
                     f"{result['refused_503']} | {result['refused_percent']} | {result['other_failures']} | "
                     f"{result['orders_per_second']} | {'có' if item['integrity']['ok'] else '**KHÔNG**'} |")
        if item["users"] == 100 and result["refused_percent"] is not None:
            refused.setdefault(result["connection_timeout_ms"], []).append(result["refused_percent"])
    mean = {timeout: sum(values) / len(values) for timeout, values in refused.items()}
    chosen = None
    if 3000 in mean and 5000 in mean:
        prefer_5s = mean[3000] > DB_WAIT_MAX_REFUSED_3S and mean[5000] < DB_WAIT_MAX_REFUSED_5S
        chosen = 5000 if prefer_5s else 3000
        lines += ["", f"100 user, trung bình các lượt: 3000 ms từ chối {mean[3000]:.2f}%, "
                      f"5000 ms từ chối {mean[5000]:.2f}%.",
                  f"Quy tắc chốt trước khi đo: chọn 3000 ms, trừ khi nó từ chối > {DB_WAIT_MAX_REFUSED_3S:g}% và "
                  f"5000 ms từ chối < {DB_WAIT_MAX_REFUSED_5S:g}%. Kết quả: **{chosen} ms**."]
    (run_dir / "DB_WAIT_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return chosen


def phase_locustfile(scenario, phase):
    if scenario == "db_timeouts" and phase.startswith("hot_"):
        return REPO / SCENARIOS["hotspot"]["locustfile"]
    return REPO / SCENARIOS[scenario]["locustfile"]


def shares_one_sku(scenario, phase):
    return scenario in SHARED_SKU_SCENARIOS or (scenario == "db_timeouts" and phase.startswith("hot_"))


def last_metric(run_dir, phase, name):
    """Sum over the application pool of the last value of a counter in `{phase}_metrics.csv`; None when never seen."""
    values = {}
    with (run_dir / f"{phase}_metrics.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["name"] == name and "HikariPool-1" in row["labels"]:
                values[row["labels"]] = float(row["value"])
    return sum(values.values()) if values else None


def db_timeouts_result(run_dir, phase, seconds, integrity=None):
    """Numbers of one phase that AC-6 (mixed load) and AC-7 (one SKU) compare."""
    with (run_dir / f"{phase}_stats.csv").open(encoding="utf-8-sig", newline="") as stream:
        total = next(row for row in csv.DictReader(stream) if row["Name"] == "Aggregated")
    refused = other = 0
    with (run_dir / f"{phase}_failures.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if "server_error 503 SERVICE_BUSY" in row["Error"]:
                refused += int(row["Occurrences"])
            else:
                other += int(row["Occurrences"])
    return {"requests": int(total["Request Count"]), "p95_ms": float(total["95%"]), "refused_503": refused,
            "other_failures": other, "pool_timeouts": last_metric(run_dir, phase, "hikaricp_connections_timeout_total"),
            "orders_per_second": round(integrity["orders_created"] / seconds, 1) if integrity else None,
            "stock_ok": integrity["ok"] if integrity else None}


def db_timeouts_report(run_dir, phases):
    """Writes DB_TIMEOUTS_REPORT.md and returns {criterion: passed}; None when its phases are missing."""
    rows = {phase: item["db_timeouts"] for phase, item in phases.items() if "db_timeouts" in item}
    lines = ["# Trước và sau khi giới hạn thời gian chờ MySQL (INFRA-01)", "",
             "Trước: chờ kết nối 30 s, không giới hạn mở kết nối và chờ trả lời, hạn ghi đơn 10 s. "
             "Sau: 3 s, 2 s, 10 s, 5 s.", "",
             "| Pha | Request | p95 (ms) | 503 | Lỗi khác | Chờ kết nối quá hạn | Đơn/giây | Kho đúng |",
             "|---|---:|---:|---:|---:|---:|---:|---|"]
    for phase, row in rows.items():
        lines.append(f"| `{phase}` | {row['requests']} | {row['p95_ms']:g} | {row['refused_503']} | "
                     f"{row['other_failures']} | {row['pool_timeouts']} | {row['orders_per_second'] or '-'} | "
                     f"{ {True: 'có', False: '**KHÔNG**', None: '-'}[row['stock_ok']] } |")

    def pick(kind, when):
        return [row for phase, row in rows.items() if phase.startswith(f"{kind}_{when}_")]

    def change(kind, field):
        before, after = ([row[field] for row in pick(kind, when)] for when in ("before", "after"))
        return round((sum(after) / len(after)) / (sum(before) / len(before)) * 100 - 100, 1)

    passed = {"AC-6": None, "AC-7": None}
    if len(pick("mix", "before")) == 2 and len(pick("mix", "after")) == 2:
        p95 = change("mix", "p95_ms")
        new_errors = sum(row["refused_503"] + row["other_failures"] for row in pick("mix", "after"))
        timeouts = [row["pool_timeouts"] for row in pick("mix", "after")]
        passed["AC-6"] = p95 <= DB_LIMITS_MAX_CHANGE_PERCENT and new_errors == 0 and timeouts == [0, 0]
        lines += ["", f"AC-6 (tải hỗn hợp): p95 trung bình đổi {p95:+}% (cho phép +{DB_LIMITS_MAX_CHANGE_PERCENT:g}%), "
                      f"{new_errors} lỗi, chờ kết nối quá hạn {timeouts}: **{'ĐẠT' if passed['AC-6'] else 'KHÔNG ĐẠT'}**."]
    if len(pick("hot", "before")) == 2 and len(pick("hot", "after")) == 2:
        rate = change("hot", "orders_per_second")
        clean = all(row["other_failures"] == 0 and row["stock_ok"] for row in pick("hot", "after"))
        passed["AC-7"] = rate >= -DB_LIMITS_MAX_CHANGE_PERCENT and clean
        lines += ["", f"AC-7 (100 khách mua một SKU): đơn/giây trung bình đổi {rate:+}% "
                      f"(cho phép -{DB_LIMITS_MAX_CHANGE_PERCENT:g}%), chỉ có 503 và kho đúng: "
                      f"{'có' if clean else 'không'}: **{'ĐẠT' if passed['AC-7'] else 'KHÔNG ĐẠT'}**."]
    (run_dir / "DB_TIMEOUTS_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return passed


def wait_for_orders_to_settle(product_id, stable_polls=3, timeout=120):
    """Server keeps committing queued orders after Locust stops; wait until the count is stable."""
    query = ("SELECT COUNT(*) FROM single_store_team.order_items "
             f"WHERE product_id={int(product_id)}")
    started = time.monotonic()
    previous, stable = None, 0
    while time.monotonic() - started < timeout:
        current = int(mysql(query))
        stable = stable + 1 if current == previous else 0
        if stable >= stable_polls:
            return round(time.monotonic() - started, 1)
        previous = current
        time.sleep(1)
    return None


def hot_product_integrity(product_id, initial_stock, locust_success, settle_seconds, query=None):
    """`query` runs the SQL; the primary by default, replica_sql to check the replica's copy."""
    query = query or mysql
    pid = int(product_id)
    # One statement reads one InnoDB snapshot, so the three numbers cannot drift apart.
    stock_after, sold, orders, movements_sum = (int(value) for value in query(
        "SELECT p.stock_quantity, "
        "(SELECT COALESCE(SUM(oi.quantity),0) FROM single_store_team.order_items oi "
        " JOIN single_store_team.orders o ON o.id=oi.order_id "
        " WHERE oi.product_id=p.id AND o.status<>'CANCELLED'), "
        "(SELECT COUNT(DISTINCT oi.order_id) FROM single_store_team.order_items oi "
        " JOIN single_store_team.orders o ON o.id=oi.order_id "
        " WHERE oi.product_id=p.id AND o.status<>'CANCELLED'), "
        "(SELECT COALESCE(SUM(m.quantity_change),0) FROM single_store_team.inventory_movements m "
        " WHERE m.product_id=p.id) "
        f"FROM single_store_team.products p WHERE p.id={pid}").split())
    ok = (initial_stock - sold == stock_after and movements_sum == stock_after
          and stock_after >= 0 and sold <= initial_stock)
    return {"initial_stock": initial_stock, "sold": sold, "orders_created": orders,
            "stock_after": stock_after, "movements_sum": movements_sum,
            "locust_201": locust_success, "settle_seconds": settle_seconds, "ok": ok}


def retry_integrity(stock_integrity, first_ok, users):
    """Each successful first request is one key; with idempotency the database holds one order per key.

    A first request still in flight when Locust stops can commit without being counted, so at most
    `users` extra orders are tolerated. Without idempotency every retry adds an order (about 2x).
    """
    orders = stock_integrity["orders_created"]
    extra = orders - first_ok
    return {"keys_ok": first_ok, "orders_created": orders, "extra_orders": extra,
            "orders_per_key": round(orders / first_ok, 3) if first_ok else None,
            "ok": 0 <= extra <= users and stock_integrity["ok"]}


class ResourceSampler(threading.Thread):
    """Sample CPU% and RSS of API, MySQL and Locust every interval into a CSV."""

    def __init__(self, path, pids, interval=2.0):
        super().__init__(daemon=True)
        import psutil
        self.psutil = psutil
        self.path = path
        self.interval = interval
        self.stopped = threading.Event()
        self.processes = {}
        for label, pid in pids.items():
            try:
                self.processes[label] = psutil.Process(pid)
            except psutil.Error:
                pass
        # One mysqld normally; in the replication scenarios "mysqld" is the primary and "mysqld_2" the
        # replica (the one started on REPLICA_DATADIR), whatever order they were started in.
        for proc in psutil.process_iter(["name", "cmdline", "status"]):
            if proc.info["name"] == "mysqld" and proc.info["status"] != psutil.STATUS_ZOMBIE:
                is_replica = any(str(REPLICA_DATADIR) in part for part in (proc.info["cmdline"] or []))
                self.processes["mysqld_2" if is_replica else "mysqld"] = proc

    def run(self):
        labels = list(self.processes)
        fields = ["elapsed_s", "system_cpu_percent"]
        for label in labels:
            fields += [f"{label}_cpu_percent", f"{label}_rss_mb"]
        for proc in self.processes.values():
            proc.cpu_percent(None)
        self.psutil.cpu_percent(None)
        started = time.monotonic()
        with self.path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            while not self.stopped.wait(self.interval):
                row = {"elapsed_s": round(time.monotonic() - started, 1),
                       "system_cpu_percent": self.psutil.cpu_percent(None)}
                for label in labels:
                    try:
                        proc = self.processes[label]
                        row[f"{label}_cpu_percent"] = proc.cpu_percent(None)
                        row[f"{label}_rss_mb"] = round(proc.memory_info().rss / 1024 / 1024, 1)
                    except self.psutil.Error:
                        row[f"{label}_cpu_percent"] = ""
                        row[f"{label}_rss_mb"] = ""
                writer.writerow(row)
                stream.flush()

    def stop(self):
        self.stopped.set()
        self.join(timeout=10)


def start_sampler(run_dir, phase, pids, metadata):
    try:
        sampler = ResourceSampler(run_dir / f"{phase}_resources.csv", pids)
    except ImportError:
        metadata["resource_sampling"] = "psutil not installed; no *_resources.csv"
        return None
    sampler.start()
    return sampler


def run_phases(run_dir, metadata, admin_email, admin_password, api, relaunch, scenario):
    admin_token = api_post("/api/auth/login", {
        "email": admin_email, "password": admin_password,
    })["accessToken"]
    with urllib.request.urlopen(HOST + "/api/products?page=0&size=20", timeout=30) as response:
        public_product_ids = [item["id"] for item in json.load(response)["items"]]
    if not public_product_ids:
        raise RuntimeError("No products available for detail GET task")
    only_smoke = os.environ.get("LOAD_SMOKE_ONLY") == "1"
    fixture_pool = []
    for index, (phase, users, seconds) in enumerate(SCENARIOS[scenario]["phases"]):
        if only_smoke and index > 0:
            break
        if metadata.get("breakpoint_reason") and not phase.startswith("recover"):
            continue
        if api["process"].poll() is not None:
            metadata["stopped_reason"] = f"API process crashed before phase {phase}"
            (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
            break
        metrics_on = obs_metrics.phase_metrics_on(phase) if scenario in OBS_SCENARIOS else None
        if metrics_on is not None:
            print(f"Restarting API for {phase} with APP_METRICS_ENABLED={str(metrics_on).lower()}", flush=True)
            restart_api(run_dir, api, relaunch, f"api_{phase}.log",
                        {"APP_METRICS_ENABLED": str(metrics_on).lower()})
        if scenario == "db_wait":
            print(f"Restarting API for {phase} with connectionTimeout={db_wait_timeout_ms(phase)} ms", flush=True)
            restart_api(run_dir, api, relaunch, f"api_{phase}.log",
                        {"SPRING_DATASOURCE_HIKARI_CONNECTIONTIMEOUT": str(db_wait_timeout_ms(phase))})
        if scenario == "db_timeouts":
            before = "_before_" in phase
            print(f"Restarting API for {phase} with {'the old' if before else 'the shipped'} DB limits", flush=True)
            restart_api(run_dir, api, relaunch, f"api_{phase}.log", DB_LIMITS_BEFORE if before else {})
        scrape = metrics_on or scenario in ("db_wait", "db_timeouts") or os.environ.get("LOAD_SCRAPE_METRICS") == "1"
        hot_product_id = None
        initial_stock = HOT_STOCK.get(phase, DEFAULT_HOT_STOCK)
        try:
            fixtures = prepare_fixtures(users, fixture_pool, admin_token, public_product_ids)
            if shares_one_sku(scenario, phase):
                hot_product_id = prepare_hot_product(phase, initial_stock, admin_token)
                fixtures = [{**fixture, "product_id": hot_product_id} for fixture in fixtures]
        except Exception as exc:
            metadata["stopped_reason"] = f"Failed to prepare fixtures for {phase} ({users} users): {exc}"
            (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
            break
        prefix = run_dir / phase
        spawn_rate = max(5, users // 10)
        command = [sys.executable, "-m", "locust", "-f", str(phase_locustfile(scenario, phase)),
                   "--headless", "--host", HOST, "-u", str(users), "-r", str(spawn_rate),
                   "-t", f"{seconds}s", "--csv", str(prefix), "--csv-full-history",
                   "--html", str(run_dir / f"{phase}_report.html")]
        print(f"Starting {phase}: {users} users for {seconds}s (spawn {spawn_rate}/s)", flush=True)
        innodb_before = innodb_counters()
        fixture_path = None
        scrape_stats = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json",
                                             prefix="single-store-load-fixtures-", delete=False) as fixture_file:
                json.dump(fixtures, fixture_file)
                fixture_path = Path(fixture_file.name)
            env = {**os.environ, "LOAD_FIXTURES_PATH": str(fixture_path)}
            if scenario == "retry":
                env["LOAD_SEND_IDEMPOTENCY_KEY"] = "0" if "nokey" in phase else "1"
            with (run_dir / f"{phase}_locust.log").open("w", encoding="utf-8") as log:
                locust = subprocess.Popen(command, cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
                sampler = start_sampler(run_dir, phase, {"api": api["process"].pid, "locust": locust.pid},
                                        metadata)
                scraper = obs_metrics.MetricsScraper(run_dir / f"{phase}_metrics.csv") if scrape else None
                if scraper is not None:
                    scraper.start()
                try:
                    returncode = locust.wait(timeout=seconds + 120)
                except subprocess.TimeoutExpired:
                    locust.kill()
                    locust.wait()
                    raise
                finally:
                    if sampler is not None:
                        sampler.stop()
                    scrape_stats = scraper.stop() if scraper is not None else None
        finally:
            if fixture_path is not None:
                fixture_path.unlink(missing_ok=True)
        phase_metadata = {"users": users, "duration_seconds": seconds, "exit_code": returncode}
        if metrics_on is not None:
            phase_metadata["metrics_enabled"] = metrics_on
        if scrape_stats is not None:
            phase_metadata["metrics_scrapes"] = scrape_stats
        if hot_product_id is not None:
            settle_seconds = wait_for_orders_to_settle(hot_product_id)
            phase_metadata["hot_product_id"] = hot_product_id
            phase_metadata["integrity"] = hot_product_integrity(
                hot_product_id, initial_stock, locust_successes(run_dir, phase), settle_seconds)
            if scenario == "db_wait":
                phase_metadata["db_wait"] = db_wait_result(
                    run_dir, phase, phase_metadata["integrity"]["orders_created"], seconds)
            if scenario == "retry":
                phase_metadata["idempotency"] = retry_integrity(
                    phase_metadata["integrity"], locust_successes(run_dir, phase, RETRY_FIRST_NAME), users)
        if scenario == "db_timeouts":
            phase_metadata["db_timeouts"] = db_timeouts_result(run_dir, phase, seconds, phase_metadata.get("integrity"))
        phase_metadata["innodb"] = innodb_delta(innodb_before, innodb_counters())
        metadata["phases"][phase] = phase_metadata
        (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        results = build_report(run_dir)
        phase_result = next((item for item in results if item["phase"] == phase), None)
        if phase_result:
            print(f"Phase {phase} finished: RPS={phase_result['rps']}, failures={phase_result['failures']} ({phase_result['failure_percent']}%), p95={phase_result['p95_ms']}ms", flush=True)
            if "integrity" in phase_metadata:
                print(f"Phase {phase} integrity: {phase_metadata['integrity']}", flush=True)
            if (scenario in STRESS_SCENARIOS and phase_result["failure_percent"] >= 40.0
                    and not phase.startswith("recover")):
                metadata["breakpoint_reason"] = f"Breakpoint crossed: failure rate {phase_result['failure_percent']}% >= 40% at phase {phase} ({users} users)"
                (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
                print(f"Stopping stress ladder: {metadata['breakpoint_reason']}", flush=True)


# ---------------------------------------------------------------------------------------------------------
# L9 replication scenario: MySQL primary on 3306 (the apt service) + a replica on REPLICA_PORT.
# The API always talks to one server: the primary, or the promoted replica after the failover phase.

REPLICA_PORT = 3307
REPLICA_SOCKET = "/var/run/mysqld/mysqld-replica.sock"
REPLICA_DATADIR = Path("/var/lib/mysql-replica")
REPLICA_ERROR_LOG = Path("/var/log/mysql/replica.err")
PRIMARY_REPLICATION_CNF = Path("/etc/mysql/mysql.conf.d/zz-replication.cnf")
GTID_OPTIONS = ("--log-bin=mysql-bin", "--binlog-format=ROW", "--gtid-mode=ON", "--enforce-gtid-consistency=ON")
CHECKSUM_TABLES = ("flyway_schema_history",) + BUSINESS_TABLES
LOAD_PRODUCT_STOCK = 100000  # prepare_fixtures() gives every user's own product this stock


def replica_sql(sql):
    return output(["mysql", "-uroot", "-S", REPLICA_SOCKET, "-N", "-e", sql])


def start_replication(run_dir):
    """Turn the apt MySQL into a GTID primary and start a replica of it; return the replica process.

    Runs before prepare_mysql(), so the replica copies the database, the application user and every row."""
    PRIMARY_REPLICATION_CNF.write_text("[mysqld]\nserver-id=1\nlog-bin=mysql-bin\nbinlog-format=ROW\n"
                                       "gtid-mode=ON\nenforce-gtid-consistency=ON\n", encoding="utf-8")
    run(["service", "mysql", "restart"])
    # Binlogs from before GTID mode hold anonymous transactions, which an auto-positioned replica refuses.
    try:
        mysql("RESET BINARY LOGS AND GTIDS")
    except subprocess.CalledProcessError:
        mysql("RESET MASTER")  # MySQL 8.0 name
    repl_password = secrets.token_urlsafe(24)
    for host in ("localhost", "127.0.0.1"):
        mysql(f"CREATE USER 'repl'@'{host}' IDENTIFIED BY '{repl_password}'; "
              f"GRANT REPLICATION SLAVE ON *.* TO 'repl'@'{host}'")
    if REPLICA_DATADIR.exists():
        raise RuntimeError(f"{REPLICA_DATADIR} exists; use a fresh Kaggle session")
    REPLICA_DATADIR.mkdir(parents=True)
    shutil.chown(REPLICA_DATADIR, "mysql", "mysql")
    common = ["/usr/sbin/mysqld", "--no-defaults", "--user=mysql", f"--datadir={REPLICA_DATADIR}",
              f"--log-error={REPLICA_ERROR_LOG}"]
    run([*common, "--initialize-insecure"])
    replica = subprocess.Popen([*common, f"--port={REPLICA_PORT}", f"--socket={REPLICA_SOCKET}",
                                "--bind-address=127.0.0.1", "--mysqlx=OFF",
                                "--pid-file=/var/run/mysqld/mysqld-replica.pid", "--server-id=2",
                                "--relay-log=relay-bin", *GTID_OPTIONS],
                               stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(60):
        if replica.poll() is not None:
            raise RuntimeError(f"Replica mysqld exited; inspect {REPLICA_ERROR_LOG}")
        try:
            replica_sql("SELECT 1")
            break
        except subprocess.CalledProcessError:
            time.sleep(1)
    else:
        raise RuntimeError(f"Replica mysqld not ready after 60 s; inspect {REPLICA_ERROR_LOG}")
    replica_sql("CHANGE REPLICATION SOURCE TO SOURCE_HOST='127.0.0.1', SOURCE_PORT=3306, SOURCE_USER='repl', "
                f"SOURCE_PASSWORD='{repl_password}', SOURCE_AUTO_POSITION=1, GET_SOURCE_PUBLIC_KEY=1, "
                "SOURCE_CONNECT_RETRY=2; START REPLICA; SET GLOBAL read_only=ON; SET GLOBAL super_read_only=ON")
    # Heartbeat row rewritten on the primary every 100 ms and read back on the replica (ReplicationMonitor).
    # Outside single_store_team, so the application never sees it.
    mysql("CREATE DATABASE repl_probe; CREATE TABLE repl_probe.heartbeat "
          "(id TINYINT PRIMARY KEY, ts DATETIME(6) NOT NULL); INSERT INTO repl_probe.heartbeat VALUES (1, NOW(6))")
    wait_for_replica()
    status = replica_status()
    if status.get("Replica_IO_Running") != "Yes" or status.get("Replica_SQL_Running") != "Yes":
        raise RuntimeError(f"Replication not running: {status.get('Last_IO_Error')} {status.get('Last_SQL_Error')}")
    print("Replica running on port", REPLICA_PORT, flush=True)
    return replica


def replica_status():
    raw = subprocess.check_output(["mysql", "-uroot", "-S", REPLICA_SOCKET, "-E", "-e", "SHOW REPLICA STATUS"],
                                  text=True)
    return {key.strip(): value.strip() for key, sep, value in
            (line.partition(":") for line in raw.splitlines()) if sep}


def wait_for_replica(timeout=120):
    """Block until the replica applied everything the primary committed so far; return the wait in ms."""
    executed = mysql("SELECT @@GLOBAL.gtid_executed").replace("\n", "")
    started = time.monotonic()
    if replica_sql(f"SELECT WAIT_FOR_EXECUTED_GTID_SET('{executed}', {timeout})") != "0":
        raise RuntimeError(f"Replica did not catch up within {timeout} s")
    return round((time.monotonic() - started) * 1000)


def table_checksums(query, database="single_store_team"):
    rows = query("CHECKSUM TABLE " + ", ".join(f"{database}.{table}" for table in CHECKSUM_TABLES))
    return {line.split("\t")[0].split(".", 1)[1]: line.split("\t")[1] for line in rows.splitlines()}


def compare_with_replica(attempts=3):
    """Checksums of every application table on both servers once the replica has caught up.

    A request still finishing on the primary between the two reads would show up as a false difference,
    so a mismatch is re-checked before it is reported."""
    for attempt in range(attempts):
        catchup_ms = wait_for_replica()
        primary = table_checksums(mysql)
        wait_for_replica()
        replica = table_checksums(replica_sql)
        different = sorted(table for table in CHECKSUM_TABLES if primary.get(table) != replica.get(table))
        if not different:
            break
        time.sleep(2)
    return {"catchup_ms": catchup_ms, "tables_checked": len(CHECKSUM_TABLES), "different_tables": different,
            "checksums_match": not different}


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1))))] if ordered else None


class ReplicationMonitor(threading.Thread):
    """Replication lag, sampled every 500 ms while a phase runs.

    The primary's heartbeat row gets a new timestamp every 100 ms; the runner remembers when it sent each
    one. Lag = how long the oldest heartbeat the replica has not applied yet has been waiting (0 when the
    replica holds the latest one). Two long-lived mysql clients fed through stdin, so sampling does not fork
    a process per query."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path = path
        self.stopped = threading.Event()
        self.lags = []

    def run(self):
        writer = subprocess.Popen(["mysql", "-uroot", "-N", "-B"], stdin=subprocess.PIPE,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
        reader = subprocess.Popen(["mysql", "-uroot", "-S", REPLICA_SOCKET, "-N", "-B", "--unbuffered"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True)
        sent = []  # (heartbeat value, monotonic time it was sent), oldest first
        started = time.monotonic()
        try:
            with self.path.open("w", encoding="utf-8", newline="") as stream:
                csv_writer = csv.writer(stream)
                csv_writer.writerow(["elapsed_s", "lag_ms"])
                tick = 0
                while not self.stopped.wait(0.1):
                    value = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
                    writer.stdin.write(f"UPDATE repl_probe.heartbeat SET ts='{value}' WHERE id=1;\n")
                    writer.stdin.flush()
                    sent.append((value, time.monotonic()))
                    tick += 1
                    if tick % 5 != 2:  # sample halfway between two heartbeats, not right after one
                        continue
                    reader.stdin.write("SELECT DATE_FORMAT(ts, '%Y-%m-%d %H:%i:%s.%f') FROM repl_probe.heartbeat;\n")
                    reader.stdin.flush()
                    applied = reader.stdout.readline().strip()
                    if not applied:
                        continue
                    now = time.monotonic()
                    waiting = next((at for value, at in sent if value > applied), None)
                    lag_ms = 0.0 if waiting is None else round((now - waiting) * 1000, 1)
                    # Heartbeats the replica already holds are no longer needed.
                    sent = [(value, at) for value, at in sent if value > applied] or sent[-1:]
                    self.lags.append(lag_ms)
                    csv_writer.writerow([round(now - started, 1), lag_ms])
                    stream.flush()
        except (BrokenPipeError, OSError):
            pass  # the primary died (failover phase): stop sampling
        finally:
            for client in (writer, reader):
                try:
                    client.stdin.close()
                except OSError:
                    pass
                stop_process(client, timeout=5)

    def stop(self):
        self.stopped.set()
        self.join(timeout=15)
        return {"samples": len(self.lags), "lag_p50_ms": percentile(self.lags, 0.5),
                "lag_p95_ms": percentile(self.lags, 0.95), "lag_max_ms": max(self.lags) if self.lags else None,
                "note": "0 = replica holds the newest heartbeat (sent every 100 ms); sampled every 500 ms"}


def run_locust(run_dir, phase, users, seconds, locustfile, fixtures, api_process, metadata,
               extra_env=None, during=None):
    """Run one Locust phase; `during(locust)` runs in this thread while Locust is running."""
    prefix = run_dir / phase
    spawn_rate = max(5, users // 10)
    command = [sys.executable, "-m", "locust", "-f", str(REPO / locustfile), "--headless", "--host", HOST,
               "-u", str(users), "-r", str(spawn_rate), "-t", f"{seconds}s", "--csv", str(prefix),
               "--csv-full-history", "--html", str(run_dir / f"{phase}_report.html")]
    print(f"Starting {phase}: {users} users for {seconds}s (spawn {spawn_rate}/s)", flush=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json",
                                     prefix="single-store-load-fixtures-", delete=False) as fixture_file:
        json.dump(fixtures, fixture_file)
        fixture_path = Path(fixture_file.name)
    try:
        env = {**os.environ, "LOAD_FIXTURES_PATH": str(fixture_path), **(extra_env or {})}
        with (run_dir / f"{phase}_locust.log").open("w", encoding="utf-8") as log:
            locust = subprocess.Popen(command, cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
            sampler = start_sampler(run_dir, phase, {"api": api_process.pid, "locust": locust.pid}, metadata)
            try:
                if during is not None:
                    during(locust)
                return locust.wait(timeout=seconds + 180)
            except BaseException:
                # Timeout, or the `during` step failed: never leave Locust running behind the runner.
                locust.kill()
                locust.wait()
                raise
            finally:
                if sampler is not None:
                    sampler.stop()
    finally:
        fixture_path.unlink(missing_ok=True)


def dump_replica(path):
    """mysqldump of the replica into a gzip file; return the seconds it took."""
    started = time.monotonic()
    with path.open("wb") as target:
        dump = subprocess.Popen(["mysqldump", "-uroot", "-S", REPLICA_SOCKET, "--single-transaction",
                                 "--set-gtid-purged=OFF", "--no-tablespaces", "--routines", "--triggers",
                                 "single_store_team"], stdout=subprocess.PIPE)
        gzip = subprocess.Popen(["gzip", "-c"], stdin=dump.stdout, stdout=target)
        dump.stdout.close()
        if gzip.wait() != 0 or dump.wait() != 0:
            raise RuntimeError("mysqldump of the replica failed")
    return round(time.monotonic() - started, 2)


def load_product_integrity(query):
    """Every user's own product: initial stock - sold = stock = sum of inventory movements."""
    bad, products = (int(value) for value in query(
        "SELECT COALESCE(SUM(CASE WHEN p.stock_quantity <> "
        f"{LOAD_PRODUCT_STOCK} - (SELECT COALESCE(SUM(oi.quantity),0) FROM single_store_team.order_items oi "
        "  JOIN single_store_team.orders o ON o.id=oi.order_id WHERE oi.product_id=p.id AND o.status<>'CANCELLED') "
        "OR p.stock_quantity <> (SELECT COALESCE(SUM(m.quantity_change),0) "
        "  FROM single_store_team.inventory_movements m WHERE m.product_id=p.id) THEN 1 ELSE 0 END),0), COUNT(*) "
        "FROM single_store_team.products p WHERE p.sku LIKE 'LOAD-%'").split())
    return {"products_checked": products, "inconsistent_products": bad, "ok": bad == 0}


def live_mysqld():
    """[(pid, command line)] of running mysqld processes. A killed mysqld whose parent never reaps it stays
    listed as a zombie (state Z, empty command line); those are skipped."""
    listing = subprocess.run(["pgrep", "-a", "-x", "mysqld"], capture_output=True, text=True).stdout
    alive = []
    for line in listing.splitlines():
        pid = int(line.split()[0])
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except (FileNotFoundError, IndexError):
            continue
        if state != "Z":
            alive.append((pid, line))
    return alive


def kill_primary():
    """SIGKILL the primary mysqld (and mysqld_safe first, which would restart it). Return the kill time."""
    for pid in subprocess.run(["pgrep", "-x", "mysqld_safe"], capture_output=True, text=True).stdout.split():
        os.kill(int(pid), signal.SIGKILL)
    # Every mysqld except the replica, which is the one started with REPLICA_DATADIR.
    servers = live_mysqld()
    primaries = [pid for pid, line in servers if str(REPLICA_DATADIR) not in line]
    if len(primaries) != 1:
        raise RuntimeError(f"Expected one primary mysqld, found: {[line for _, line in servers]}")
    killed_at = time.time()
    os.kill(primaries[0], signal.SIGKILL)
    return killed_at


def gtid_count(gtid_set):
    """Number of transactions in a GTID set such as 'uuid:1-5:9,uuid2:3'."""
    total = 0
    for member in gtid_set.replace("\\n", "").replace("\n", "").split(","):
        for interval in member.strip().split(":")[1:]:
            low, _, high = interval.partition("-")
            total += int(high or low) - int(low) + 1
    return total


def promote_replica(timeout=300):
    """Make the replica a writable primary without dropping what it already received.

    RESET REPLICA ALL deletes the relay log. Resetting while the applier is behind throws away
    transactions the primary had already acknowledged (first Kaggle run: 210 orders), so the replica
    first stops fetching, applies its whole relay log, and only then is reset. Returns how many
    received transactions were still unapplied at that moment and how long applying them took."""
    replica_sql("STOP REPLICA IO_THREAD")
    received = replica_sql("SELECT RECEIVED_TRANSACTION_SET FROM performance_schema.replication_connection_status"
                           ).replace("\\n", "").replace("\n", "")
    pending = gtid_count(replica_sql(f"SELECT GTID_SUBTRACT('{received}', @@GLOBAL.gtid_executed)"))
    replica_sql("START REPLICA SQL_THREAD")  # no-op unless the applier had stopped
    started = time.monotonic()
    complete = False
    while time.monotonic() - started < timeout:
        if replica_sql(f"SELECT WAIT_FOR_EXECUTED_GTID_SET('{received}', 1)") == "0":
            complete = True
            break
        # A transaction cut off by the kill is listed as received but can never be applied.
        if "read all relay log" in replica_status().get("Replica_SQL_Running_State", ""):
            break
    replica_sql("STOP REPLICA")  # waits for the applier workers to finish what they were given
    applied_seconds = round(time.monotonic() - started, 2)
    unapplied = gtid_count(replica_sql(f"SELECT GTID_SUBTRACT('{received}', @@GLOBAL.gtid_executed)"))
    replica_sql("RESET REPLICA ALL; SET GLOBAL super_read_only=OFF; SET GLOBAL read_only=OFF")
    return {"pending_at_promote": pending, "apply_seconds": applied_seconds,
            "relay_log_applied": complete, "received_but_unapplied": unapplied}


def promoted_order_ids():
    """Order ids on the promoted replica, read before any new API writes to it (ids get reused after)."""
    return {int(value) for value in replica_sql("SELECT id FROM single_store_team.orders").split()}


def failover_result(ack_path, killed_at, promoted_at, relaunched_at, api_ready_at, present_ids):
    """RTO and RPO of one failover from the acknowledgement log of locustfile_failover.py.

    Every 201 logged before the new API was launched came from the old primary (some arrive a few ms
    after the kill, for requests committed just before it); every one of those must be in `present_ids`,
    the promoted replica's orders before the new API wrote anything. RTO runs from the kill to the first
    201 of the new API. An order id acknowledged twice means the new primary handed out an id whose
    original order it never received: an independent sign of lost orders."""
    acks = []
    if ack_path.is_file():
        for line in ack_path.read_text(encoding="utf-8").splitlines():
            order_id, _, at = line.partition("\t")
            if order_id.isdigit():
                acks.append((int(order_id), float(at)))
    old_primary = [order_id for order_id, at in acks if at <= relaunched_at]
    new_primary = [at for _, at in acks if at > relaunched_at]
    lost = sorted(order_id for order_id in old_primary if order_id not in present_ids)
    reused = sorted({order_id for order_id, count in Counter(order_id for order_id, _ in acks).items() if count > 1})
    return {"acknowledged_before_kill": sum(1 for _, at in acks if at <= killed_at),
            "acknowledged_old_primary": len(old_primary), "acknowledged_after_kill": len(new_primary),
            "lost_acknowledged_orders": len(lost), "lost_order_ids_sample": lost[:20],
            "reused_order_ids": len(reused), "reused_order_ids_sample": reused[:20],
            "promote_seconds": round(promoted_at - killed_at, 2),
            "api_ready_seconds": round(api_ready_at - killed_at, 2) if api_ready_at else None,
            "rto_seconds": round(min(new_primary) - killed_at, 2) if new_primary else None}


def run_replication(run_dir, metadata, admin_email, admin_password, api, relaunch):
    """Phases of REPLICATION_PHASES plus a restore check; `api` holds the running API, swapped on failover."""
    admin_token = api_post("/api/auth/login", {"email": admin_email, "password": admin_password})["accessToken"]
    with urllib.request.urlopen(HOST + "/api/products?page=0&size=20", timeout=30) as response:
        public_product_ids = [item["id"] for item in json.load(response)["items"]]
    if not public_product_ids:
        raise RuntimeError("No products available for detail GET task")
    smoke = os.environ.get("LOAD_SMOKE_ONLY") == "1"
    metadata["replication_smoke"] = smoke
    pool = []

    def save():
        (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    for phase, users, seconds in REPLICATION_PHASES:
        if smoke:
            users = min(users, REPLICATION_SMOKE["users"])
            seconds = REPLICATION_SMOKE["failover_seconds" if phase.startswith("failover") else "seconds"]
        if api["process"].poll() is not None:
            metadata["stopped_reason"] = f"API process crashed before phase {phase}"
            save()
            break
        fixtures = prepare_fixtures(users, pool, admin_token, public_product_ids)
        phase_metadata = {"users": users, "duration_seconds": seconds}
        locustfile, extra_env, during, hot_product_id = "performance/locustfile.py", {}, None, None
        failover = {}
        if phase.startswith("repl_hotspot"):
            hot_product_id = prepare_hot_product(phase, DEFAULT_HOT_STOCK, admin_token)
            fixtures = [{**fixture, "product_id": hot_product_id} for fixture in fixtures]
            locustfile = "performance/locustfile_hotspot.py"
        elif phase.startswith("backup_on"):
            dumps = []

            def during(locust, dumps=dumps):
                while locust.poll() is None:
                    dumps.append(dump_replica(Path(f"/tmp/replica-backup-{len(dumps) % 2}.sql.gz")))
                    time.sleep(2)
            phase_metadata["backup"] = dumps
        elif phase.startswith("failover"):
            locustfile = "performance/locustfile_failover.py"
            ack_path = run_dir / f"{phase}_acks.tsv"
            extra_env = {"LOAD_ACK_PATH": str(ack_path)}
            kill_after = REPLICATION_SMOKE["kill_after"] if smoke else FAILOVER_KILL_AFTER

            def during(locust):
                time.sleep(kill_after)
                failover["killed_at"] = kill_primary()
                print(f"Primary killed at +{kill_after}s; promoting the replica", flush=True)
                failover["promotion"] = promote_replica()
                failover["promoted_at"] = time.time()
                failover["present_ids"] = promoted_order_ids()
                print(f"Replica promoted: {failover['promotion']}", flush=True)
                stop_process(api["process"])
                api["log"].close()
                env = {**relaunch["env"], "DB_URL": database_url(REPLICA_PORT)}
                failover["relaunched_at"] = time.time()
                api["process"], api["log"] = launch_api(run_dir, relaunch["jar"], env, "api_after_failover.log")
                failover["api_ready_at"] = time.time()
                print(f"API restarted on the promoted replica after "
                      f"{round(failover['api_ready_at'] - failover['killed_at'], 1)} s", flush=True)
        monitor = None
        if not phase.startswith("failover"):
            monitor = ReplicationMonitor(run_dir / f"{phase}_replication.csv")
            monitor.start()
        try:
            phase_metadata["exit_code"] = run_locust(run_dir, phase, users, seconds, locustfile, fixtures,
                                                     api["process"], metadata, extra_env, during)
        finally:
            if monitor is not None:
                phase_metadata["replication"] = monitor.stop()
        if phase.startswith("backup_on"):
            durations = phase_metadata["backup"]
            phase_metadata["backup"] = {
                "dumps": len(durations), "avg_seconds": round(sum(durations) / len(durations), 2) if durations else None,
                "max_seconds": max(durations) if durations else None,
                "bytes": Path("/tmp/replica-backup-0.sql.gz").stat().st_size if durations else None}
        if phase.startswith("failover"):
            phase_metadata["failover"] = failover_result(
                ack_path, failover["killed_at"], failover["promoted_at"], failover["relaunched_at"],
                failover.get("api_ready_at"), failover["present_ids"])
            phase_metadata["failover"].update(failover["promotion"])
            phase_metadata["failover"]["kill_after_seconds"] = kill_after
            phase_metadata["failover"]["stock_integrity"] = load_product_integrity(replica_sql)
            phase_metadata["failover"]["ok"] = (phase_metadata["failover"]["lost_acknowledged_orders"] == 0
                                                and phase_metadata["failover"]["reused_order_ids"] == 0
                                                and phase_metadata["failover"]["stock_integrity"]["ok"])
        else:
            if hot_product_id is not None:
                settle = wait_for_orders_to_settle(hot_product_id)
                success = locust_successes(run_dir, phase)
                phase_metadata["hot_product_id"] = hot_product_id
                phase_metadata["integrity"] = hot_product_integrity(hot_product_id, DEFAULT_HOT_STOCK, success, settle)
            else:
                time.sleep(3)  # let requests that were in flight when Locust stopped commit
            phase_metadata["replication"].update(compare_with_replica())
            if hot_product_id is not None:
                phase_metadata["integrity_replica"] = hot_product_integrity(
                    hot_product_id, DEFAULT_HOT_STOCK, phase_metadata["integrity"]["locust_201"],
                    phase_metadata["integrity"]["settle_seconds"], query=replica_sql)
        metadata["phases"][phase] = phase_metadata
        save()
        if phase == "backup_on_30" or (smoke and phase.startswith("backup_on")):
            metadata["restore"] = restore_check()
            save()
        results = build_report(run_dir)
        row = next((item for item in results if item["phase"] == phase), None)
        if row:
            print(f"Phase {phase} finished: RPS={row['rps']}, failures={row['failures']} "
                  f"({row['failure_percent']}%), p95={row['p95_ms']}ms", flush=True)
        print(f"Phase {phase} details: {json.dumps({k: v for k, v in phase_metadata.items() if k not in ('users', 'duration_seconds')})}",
              flush=True)


def restore_check():
    """Dump the idle replica, restore into a scratch schema on the primary (not replicated) and compare."""
    wait_for_replica()
    path = Path("/tmp/replica-restore-check.sql.gz")
    dump_seconds = dump_replica(path)
    mysql("SET SESSION sql_log_bin=0; CREATE DATABASE restore_check")
    started = time.monotonic()
    with path.open("rb") as source:
        gunzip = subprocess.Popen(["gunzip", "-c"], stdin=source, stdout=subprocess.PIPE)
        load = subprocess.run(["mysql", "-uroot", "--init-command=SET SESSION sql_log_bin=0", "restore_check"],
                              stdin=gunzip.stdout, capture_output=True)
        gunzip.stdout.close()
        gunzip.wait()
    restore_seconds = round(time.monotonic() - started, 2)
    try:
        if load.returncode != 0:
            raise RuntimeError(f"Restore failed: {load.stderr.decode(errors='replace')[-300:]}")
        restored = table_checksums(mysql, "restore_check")
        source = table_checksums(replica_sql)
        different = sorted(table for table in CHECKSUM_TABLES if restored.get(table) != source.get(table))
    finally:
        mysql("SET SESSION sql_log_bin=0; DROP DATABASE IF EXISTS restore_check")
    result = {"bytes": path.stat().st_size, "dump_seconds": dump_seconds, "restore_seconds": restore_seconds,
              "orders": int(replica_sql("SELECT COUNT(*) FROM single_store_team.orders")),
              "different_tables": different, "checksums_match": not different}
    print(f"Restore check: {result}", flush=True)
    return result


# ---------------------------------------------------------------------------------------------------------------
# Spec L9 part 2: public catalog reads from the replica (scenario "read_replica")

# Catalog reads = product search (page + count, both with LIKE) and product detail by id. Order placement also
# reads products, but with "id IN (...)", "FOR UPDATE" or "SELECT stock_quantity ..."; those are excluded.
PRODUCT_DIGESTS = ("FROM performance_schema.events_statements_summary_by_digest WHERE SCHEMA_NAME = 'single_store_team' "
                   "AND DIGEST_TEXT LIKE 'SELECT%`products`%'")
CATALOG_FILTER = ("AND DIGEST_TEXT NOT LIKE '%FOR UPDATE%' AND DIGEST_TEXT NOT LIKE '%IN (%' "
                  "AND DIGEST_TEXT NOT LIKE 'SELECT `stock_quantity`%'")
CATALOG_SELECTS = f"SELECT COALESCE(SUM(COUNT_STAR), 0) {PRODUCT_DIGESTS} {CATALOG_FILTER}"
OTHER_PRODUCT_SELECTS = (f"SELECT COALESCE(SUM(COUNT_STAR), 0) {PRODUCT_DIGESTS} "
                         f"AND NOT (DIGEST_TEXT NOT LIKE '%FOR UPDATE%' AND DIGEST_TEXT NOT LIKE '%IN (%' "
                         "AND DIGEST_TEXT NOT LIKE 'SELECT `stock_quantity`%')")
TOP_PRODUCT_DIGESTS = f"SELECT COUNT_STAR, LEFT(DIGEST_TEXT, 200) {PRODUCT_DIGESTS} ORDER BY COUNT_STAR DESC LIMIT 8"


def reset_statement_counts():
    for query in (mysql, replica_sql):
        query("TRUNCATE performance_schema.events_statements_summary_by_digest")


def statement_counts():
    """Product SELECTs the application sent to each server since reset_statement_counts().

    "catalog" = search and detail reads; "other" = the reads of order placement (see CATALOG_FILTER). The
    most frequent product digests are kept so the classification can be audited."""
    counts = {}
    for server, query in (("primary", mysql), ("replica", replica_sql)):
        top = [line.split("\t", 1) for line in query(TOP_PRODUCT_DIGESTS).splitlines() if "\t" in line]
        counts[server] = {"catalog_selects": int(query(CATALOG_SELECTS)),
                          "other_product_selects": int(query(OTHER_PRODUCT_SELECTS)),
                          "top_product_digests": [[int(count), text] for count, text in top]}
    catalog_total = counts["primary"]["catalog_selects"] + counts["replica"]["catalog_selects"]
    counts["replica_catalog_share"] = (round(counts["replica"]["catalog_selects"] / catalog_total, 4)
                                       if catalog_total else None)
    return counts


def resource_means(run_dir, phase):
    """Mean CPU% (of one core) per process over a phase, from *_resources.csv."""
    path = run_dir / f"{phase}_resources.csv"
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    means = {}
    for column in (rows[0].keys() if rows else ()):
        if column.endswith("_cpu_percent"):
            values = [float(row[column]) for row in rows if row[column] not in ("", None)]
            if values:
                means[column.replace("_cpu_percent", "")] = round(sum(values) / len(values), 1)
    return means


def set_read_replica(run_dir, api, relaunch, enabled, metadata):
    """Restart the API with the read replica on or off (same JAR, same JWT secret)."""
    if api.get("read_replica") == enabled:
        return
    stop_process(api["process"])
    api["log"].close()
    env = {**relaunch["env"], "READ_REPLICA_ENABLED": "true" if enabled else "false",
           "READ_REPLICA_URL": database_url(REPLICA_PORT)}
    name = f"api_read_replica_{'on' if enabled else 'off'}_{len(metadata.setdefault('api_restarts', [])) + 1}.log"
    started = time.time()
    api["process"], api["log"] = launch_api(run_dir, relaunch["jar"], env, name)
    api["read_replica"] = enabled
    metadata["api_restarts"].append({"read_replica": enabled, "log": name,
                                     "seconds": round(time.time() - started, 1)})
    print(f"API restarted with the read replica {'on' if enabled else 'off'} ({name})", flush=True)


def outage_window_rates(events_path, killed_at, restarted_at):
    """Success rate per request kind inside [killed_at, restarted_at] and outside it."""
    inside, outside = {}, {}
    if events_path.is_file():
        for line in events_path.read_text(encoding="utf-8").splitlines():
            parts = line.split("\t")
            if len(parts) != 3:
                continue
            at, kind, ok = float(parts[0]), parts[1], parts[2] == "1"
            bucket = inside if killed_at <= at <= restarted_at else outside
            total, good = bucket.get(kind, (0, 0))
            bucket[kind] = (total + 1, good + ok)

    def rates(bucket):
        return {kind: {"requests": total, "ok": good, "success_percent": round(100 * good / total, 1)}
                for kind, (total, good) in sorted(bucket.items())}
    return {"outage": rates(inside), "outside": rates(outside)}


def start_primary():
    """Start the primary mysqld directly: Ubuntu's mysqld_safe refuses to start while another mysqld (the
    replica) is running. Same configuration as before (/etc/mysql, including the replication settings)."""
    # The killed mysqld may linger as a zombie, so its socket lock files still name a "live" pid. The replica
    # uses its own socket (REPLICA_SOCKET) and has X Protocol off, so these files are the primary's only.
    for name in ("mysqld.sock", "mysqld.sock.lock", "mysqlx.sock", "mysqlx.sock.lock"):
        Path("/var/run/mysqld", name).unlink(missing_ok=True)
    with Path("/var/log/mysql/primary-restart.log").open("a") as log:
        subprocess.Popen(["mysqld", "--user=mysql"], stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(60):
        try:
            mysql("SELECT 1")
            return
        except subprocess.CalledProcessError:
            time.sleep(1)
    raise RuntimeError("Primary MySQL did not come back after the outage")


def seed_busy_products(count):
    """`count` ACTIVE products named from SEED_WORDS, inserted on the primary in one statement (replicated)."""
    words = ", ".join(f"'{word}'" for word in SEED_WORDS)
    started = time.monotonic()
    mysql("SET SESSION cte_max_recursion_depth = 1000000; "
          "INSERT INTO single_store_team.products (sku, name, description, price, stock_quantity, status) "
          f"WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < {count}) "
          f"SELECT CONCAT('SEED-', n), CONCAT(ELT(1 + n % 20, {words}), ' ', n % 100, ' ', "
          f"ELT(1 + (n DIV 20) % 20, {words})), 'seed for the busy-primary phases', 1000, 0, 'ACTIVE' FROM seq")
    wait_for_replica()
    return {"products": count, "seconds": round(time.monotonic() - started, 1)}


def process_threads(pid):
    try:
        return [int(tid) for tid in os.listdir(f"/proc/{pid}/task")]
    except FileNotFoundError:
        return []


def pin(pid, cpus):
    """CPU affinity for every thread of `pid`; new threads inherit it from their creator. Returns True if every
    thread now reports exactly `cpus`.

    Runs `taskset -a` as the process owner: Kaggle's container gives root no CAP_SYS_NICE, so root may not
    change the affinity of mysqld (user mysql), but the owner always may (first Kaggle run: the primary was
    "pinned" to one core and still used 324% CPU)."""
    owner = os.stat(f"/proc/{pid}").st_uid
    cpu_list = ",".join(str(cpu) for cpu in sorted(cpus))
    result = subprocess.run(["taskset", "-a", "-cp", cpu_list, str(pid)], capture_output=True, text=True,
                            user=owner)
    if result.returncode != 0:
        print(f"taskset {pid} failed: {result.stderr.strip()[-200:]}", flush=True)
    return affinity_of(pid) == {frozenset(cpus)}


def cpu_set(cpu_list):
    """'0-2,5' -> frozenset({0, 1, 2, 5}) (the format of Cpus_allowed_list in /proc)."""
    cpus = set()
    for part in cpu_list.split(","):
        low, _, high = part.strip().partition("-")
        cpus.update(range(int(low), int(high or low) + 1))
    return frozenset(cpus)


def affinity_of(pid):
    """The distinct CPU sets the threads of a process may run on, e.g. {frozenset({0})}."""
    sets = set()
    for tid in process_threads(pid):
        try:
            for line in Path(f"/proc/{pid}/task/{tid}/status").read_text().splitlines():
                if line.startswith("Cpus_allowed_list:"):
                    sets.add(cpu_set(line.split(":", 1)[1]))
        except FileNotFoundError:
            pass
    return sets


def mysqld_pids():
    return {"replica" if str(REPLICA_DATADIR) in line else "primary": pid for pid, line in live_mysqld()}


def busy_pinning(api_pid):
    """Primary on CPU 0, replica on CPU 1, API and Locust on the rest: the primary behaves like a separate,
    small and busy machine. Returns the plan with what was verified, or None with fewer than 4 CPUs."""
    cpus = sorted(os.sched_getaffinity(0))
    if len(cpus) < 4:
        return None
    servers = mysqld_pids()
    plan = {"primary": {cpus[0]}, "replica": {cpus[1]}, "api": set(cpus[2:])}
    verified = {"primary": pin(servers["primary"], plan["primary"]),
                "replica": pin(servers["replica"], plan["replica"]),
                "api": pin(api_pid, plan["api"])}
    print(f"CPU pinning {({name: sorted(value) for name, value in plan.items()})}: verified {verified}", flush=True)
    return {**{name: sorted(value) for name, value in plan.items()}, "verified": verified}


def unpin(api_pid):
    every = set(os.sched_getaffinity(0))
    for pid in [*mysqld_pids().values(), api_pid]:
        pin(pid, every)


def run_read_replica(run_dir, metadata, admin_email, admin_password, api, relaunch):
    """Phases of READ_REPLICA_PHASES (spec L9 part 2: AC-7, AC-9, AC-10)."""
    admin_token = api_post("/api/auth/login", {"email": admin_email, "password": admin_password})["accessToken"]
    with urllib.request.urlopen(HOST + "/api/products?page=0&size=20", timeout=30) as response:
        public_product_ids = [item["id"] for item in json.load(response)["items"]]
    if not public_product_ids:
        raise RuntimeError("No products available for detail GET task")
    smoke = os.environ.get("LOAD_SMOKE_ONLY") == "1"
    metadata["read_replica_smoke"] = smoke
    api["read_replica"] = False
    pool = []
    seeded = False

    def save():
        (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    for phase, users, seconds, enabled in READ_REPLICA_PHASES:
        if smoke:
            users, seconds = min(users, READ_REPLICA_SMOKE["users"]), READ_REPLICA_SMOKE["seconds"]
        busy = phase.startswith("busy")
        if busy and not seeded:
            metadata["busy_seed"] = seed_busy_products(
                READ_REPLICA_SMOKE["seed_products"] if smoke else BUSY_SEED_PRODUCTS)
            seeded = True
            save()
        set_read_replica(run_dir, api, relaunch, enabled, metadata)
        fixtures = prepare_fixtures(users, pool, admin_token, public_product_ids)
        phase_metadata = {"users": users, "duration_seconds": seconds, "read_replica": enabled}
        locustfile, extra_env, during = "performance/locustfile.py", {}, None
        outage = {}
        if phase.startswith("degraded"):
            locustfile = "performance/locustfile_degraded.py"
            events_path = run_dir / f"{phase}_events.tsv"
            extra_env = {"LOAD_EVENTS_PATH": str(events_path)}
            kill_at, back_at = READ_REPLICA_SMOKE["outage"] if smoke else DEGRADED_OUTAGE

            def during(locust, kill_at=kill_at, back_at=back_at):
                time.sleep(kill_at)
                outage["killed_at"] = kill_primary()
                print(f"Primary killed at +{kill_at}s", flush=True)
                time.sleep(max(0.0, back_at - kill_at))
                start_primary()
                outage["restarted_at"] = time.time()
                print(f"Primary back after {round(outage['restarted_at'] - outage['killed_at'], 1)} s", flush=True)
        elif busy:
            locustfile = "performance/locustfile_busy.py"
            searchers = min(BUSY_SEARCHERS, users * 2 // 3)
            extra_env = {"LOAD_SEARCHERS": str(searchers), "LOAD_BUYERS": str(users - searchers),
                         "LOAD_SEED_WORDS": ",".join(SEED_WORDS)}
            phase_metadata["pinning"] = busy_pinning(api["process"].pid)

            def during(locust):
                if phase_metadata["pinning"]:
                    time.sleep(1)
                    phase_metadata["pinning"]["verified"]["locust"] = pin(
                        locust.pid, set(phase_metadata["pinning"]["api"]))
        reset_statement_counts()
        try:
            phase_metadata["exit_code"] = run_locust(run_dir, phase, users, seconds, locustfile, fixtures,
                                                     api["process"], metadata, extra_env, during)
        finally:
            if busy and phase_metadata.get("pinning"):
                unpin(api["process"].pid)
        phase_metadata["statements"] = statement_counts()
        phase_metadata["cpu_mean_percent"] = resource_means(run_dir, phase)
        if outage:
            phase_metadata["outage"] = {
                "kill_at_seconds": kill_at, "seconds_down": round(outage["restarted_at"] - outage["killed_at"], 1),
                **outage_window_rates(events_path, outage["killed_at"], outage["restarted_at"])}
        time.sleep(3)  # let requests that were in flight when Locust stopped commit
        phase_metadata["replication"] = compare_with_replica()
        metadata["phases"][phase] = phase_metadata
        save()
        results = build_report(run_dir)
        row = next((item for item in results if item["phase"] == phase), None)
        if row:
            print(f"Phase {phase} finished: RPS={row['rps']}, failures={row['failures']} "
                  f"({row['failure_percent']}%), p95={row['p95_ms']}ms", flush=True)
        print(f"Phase {phase} details: {json.dumps({k: v for k, v in phase_metadata.items() if k not in ('users', 'duration_seconds')})}",
              flush=True)


def main():
    if not WORKING.is_dir() or getattr(os, "geteuid", lambda: -1)() != 0 or platform.system() != "Linux":
        raise RuntimeError("Only run this script as root inside a Kaggle Linux CPU notebook")
    scenario = os.environ.get("LOAD_SCENARIO", "stress")
    if scenario not in SCENARIOS:
        raise ValueError(f"LOAD_SCENARIO must be one of {sorted(SCENARIOS)}, got {scenario!r}")
    if output(["git", "status", "--porcelain"]):
        raise RuntimeError("Commit source changes before benchmarking; use a clean Git checkout")
    run_dir = WORKING / "single_store_load" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir.mkdir(parents=True, exist_ok=False)
    print(f"Evidence directory: {run_dir}", flush=True)
    process = None
    api_log = None
    replica = None
    try:
        prepare_system()
        if scenario in ("replication", "read_replica"):
            replica = start_replication(run_dir)
        database_password, mysql_version = prepare_mysql()
        if scenario == "milestones":
            import kaggle_milestones
            kaggle_milestones.run_all(run_dir, database_password)
            return
        process, api_log, admin_email, admin_password, relaunch = start_api(run_dir, database_password)
        metadata = {
            "started_at_utc": datetime.now(timezone.utc).isoformat(),
            "environment": "Kaggle CPU Notebook", "scenario": scenario,
            "git_commit": output(["git", "rev-parse", "HEAD"]),
            "cpu_count": os.cpu_count(), "memory_gb": memory_gb(),
            "java_version": output(["java", "-version"]).splitlines()[0],
            "mysql_version": mysql_version,
            "locust_version": output([sys.executable, "-m", "locust", "--version"]),
            "phases": {},
        }
        (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        api = {"process": process, "log": api_log}
        try:
            if scenario in ("replication", "read_replica"):
                runner = run_replication if scenario == "replication" else run_read_replica
                runner(run_dir, metadata, admin_email, admin_password, api, relaunch)
            else:
                run_phases(run_dir, metadata, admin_email, admin_password, api, relaunch, scenario)
        finally:
            process, api_log = api["process"], api["log"]
        if scenario in OBS_SCENARIOS:
            for row in obs_report.write_report(run_dir):
                print(f"OBS pair {row['base']} #{row['index']}: p95 +{row['p95_increase_percent']}%, "
                      f"RPS -{row['rps_decrease_percent']}%, API CPU +{row['api_cpu_increase_points']} points, "
                      f"{'pass' if row['pass'] else 'FAIL'}", flush=True)
        if scenario == "db_wait":
            print(f"Chosen connectionTimeout: {db_wait_report(run_dir, metadata['phases'])} ms", flush=True)
            print((run_dir / "DB_WAIT_REPORT.md").read_text(encoding="utf-8"), flush=True)
        if scenario == "db_timeouts":
            print(f"Criteria: {db_timeouts_report(run_dir, metadata['phases'])}", flush=True)
            print((run_dir / "DB_TIMEOUTS_REPORT.md").read_text(encoding="utf-8"), flush=True)
        print(f"Finished. Download {run_dir} (CSV, HTML, logs, REPORT.md).", flush=True)
    finally:
        stop_process(process)
        if api_log is not None:
            api_log.close()
        if replica is not None:
            stop_process(replica, timeout=60)
            if REPLICA_ERROR_LOG.is_file():
                shutil.copy(REPLICA_ERROR_LOG, run_dir / "replica_mysqld.log")


if __name__ == "__main__":
    main()
