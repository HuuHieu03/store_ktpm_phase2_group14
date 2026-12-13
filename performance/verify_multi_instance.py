#!/usr/bin/env python3
"""Automated verification and performance/failover test runner for the
Multi-Instance (Nginx + api-1 + api-2 + Redis + MySQL) architecture.

Uses only the Python standard library so it runs directly on Windows/Linux/macOS.

Examples:
    python performance/verify_multi_instance.py --suites A,B,C,D
    python performance/verify_multi_instance.py --suites A,D --base-url http://127.0.0.1:18081
    python performance/verify_multi_instance.py --suites B --workers 30 --duration 45
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request


@dataclass
class HttpResult:
    status: int
    latency_ms: float
    body: str
    headers: dict[str, str]
    error: str | None = None


@dataclass
class EndpointStats:
    latencies_ms: list[float] = field(default_factory=list)
    errors: int = 0
    statuses: dict[int, int] = field(default_factory=dict)

    def record(self, res: HttpResult, expected_statuses: tuple[int, ...] = (200, 201, 204)) -> None:
        self.latencies_ms.append(res.latency_ms)
        self.statuses[res.status] = self.statuses.get(res.status, 0) + 1
        if res.status not in expected_statuses:
            self.errors += 1

    def summary(self, elapsed_s: float) -> dict:
        lats = sorted(self.latencies_ms)
        count = len(lats)
        if count == 0:
            return {"count": 0, "errors": 0, "error_pct": 0.0, "rps": 0.0,
                    "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "avg_ms": 0.0, "statuses": {}}
        return {
            "count": count,
            "errors": self.errors,
            "error_pct": round(self.errors * 100.0 / count, 2),
            "rps": round(count / max(elapsed_s, 0.001), 2),
            "p50_ms": round(percentile(lats, 50), 2),
            "p95_ms": round(percentile(lats, 95), 2),
            "p99_ms": round(percentile(lats, 99), 2),
            "avg_ms": round(statistics.fmean(lats), 2),
            "statuses": self.statuses,
        }


def percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = int(round((pct / 100.0) * (len(sorted_vals) - 1)))
    idx = max(0, min(len(sorted_vals) - 1, idx))
    return sorted_vals[idx]


def http_request(
    base_url: str,
    method: str,
    path: str,
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> HttpResult:
    url = base_url.rstrip("/") + path
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            elapsed = (time.perf_counter() - start) * 1000.0
            return HttpResult(resp.status, elapsed, body, dict(resp.headers.items()))
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", errors="replace") if err.fp else ""
        elapsed = (time.perf_counter() - start) * 1000.0
        return HttpResult(err.code, elapsed, body, dict(err.headers.items()) if err.headers else {}, str(err))
    except Exception as exc:
        elapsed = (time.perf_counter() - start) * 1000.0
        return HttpResult(0, elapsed, "", {}, str(exc))


def run_cmd(args: list[str], timeout: float = 30.0) -> tuple[int, str, str]:
    proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def load_dotenv(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.is_file():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def redis_info(section: str = "stats") -> dict[str, str]:
    code, out, _ = run_cmd(["docker", "compose", "exec", "-T", "redis", "redis-cli", "INFO", section])
    if code != 0:
        return {}
    result: dict[str, str] = {}
    for line in out.splitlines():
        if ":" in line and not line.startswith("#"):
            k, v = line.split(":", 1)
            result[k.strip()] = v.strip()
    return result


def redis_dbsize() -> int | None:
    code, out, _ = run_cmd(["docker", "compose", "exec", "-T", "redis", "redis-cli", "DBSIZE"])
    if code != 0:
        return None
    digits = "".join(ch for ch in out if ch.isdigit())
    return int(digits) if digits else None


def docker_stats_snapshot() -> list[dict[str, str]]:
    fmt = "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.MemPerc}}"
    code, out, _ = run_cmd(["docker", "stats", "--no-stream", "--format", fmt])
    if code != 0:
        return []
    rows = []
    for line in out.splitlines():
        parts = line.split("|")
        if len(parts) == 4 and "single-store-team" in parts[0]:
            rows.append({
                "container": parts[0],
                "cpu": parts[1],
                "mem_usage": parts[2],
                "mem_perc": parts[3],
            })
    return rows


def mysql_innodb_locks(env: dict[str, str]) -> dict[str, int]:
    user = env.get("MYSQL_USER", "single_store_team_user")
    password = env.get("MYSQL_PASSWORD", "")
    if not password:
        return {}
    sql = "SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_row_lock_waits','Innodb_row_lock_time','Innodb_deadlocks');"
    code, out, _ = run_cmd([
        "docker", "compose", "exec", "-T", "-e", f"MYSQL_PWD={password}",
        "mysql", "mysql", "-N", "-u", user, "single_store_team", "-e", sql
    ])
    if code != 0:
        return {}
    metrics: dict[str, int] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            metrics[parts[0]] = int(parts[1])
    return metrics


# ---------------------------------------------------------------------------
# Suite A: Load Balancing & Cross-Node Consistency
# ---------------------------------------------------------------------------
def run_suite_a(base_url: str, env: dict[str, str], test_rate_limit: bool) -> dict:
    print("\n=== Suite A: Load Balancing & Cross-Node Consistency ===")
    results: dict = {}

    # TC-A1: Nginx Round-Robin across api-1 and api-2
    instances: dict[str, int] = {}
    for _ in range(20):
        res = http_request(base_url, "GET", "/api/health")
        if res.status == 200:
            inst = json.loads(res.body).get("instance", "unknown")
            instances[inst] = instances.get(inst, 0) + 1
    tc_a1_pass = len(instances) >= 2 and sum(instances.values()) == 20
    results["TC-A1_load_balancing"] = {"pass": tc_a1_pass, "distribution": instances}
    print(f"  [TC-A1] Load balancing (/api/health x20): {instances} -> {'PASS' if tc_a1_pass else 'FAIL'}")

    # TC-A2: Product Cache population & Cross-Node invalidation (if admin creds available)
    prod_res = http_request(base_url, "GET", "/api/products?page=0&size=20")
    dbsize_after_read = redis_dbsize()
    admin_email = env.get("BOOTSTRAP_ADMIN_EMAIL", "")
    admin_pass = env.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if admin_email and admin_pass and prod_res.status == 200:
        login_res = http_request(base_url, "POST", "/api/auth/login",
                                 {"email": admin_email, "password": admin_pass},
                                 headers={"X-Forwarded-For": f"198.51.100.{random.randint(10, 200)}"})
        if login_res.status == 200:
            token = json.loads(login_res.body)["accessToken"]
            auth = {"Authorization": f"Bearer {token}"}
            sku = f"SYNC-{int(time.time())}"
            create = http_request(base_url, "POST", "/api/products", {
                "sku": sku, "name": "Sync Test", "description": "multi-instance",
                "price": 100000, "stockQuantity": 50
            }, headers=auth)
            if create.status == 201:
                pid = json.loads(create.body)["id"]
                http_request(base_url, "GET", f"/api/products/{pid}")  # populate Redis detail cache
                http_request(base_url, "PUT", f"/api/products/{pid}", {
                    "name": "Sync Test Updated", "description": "multi-instance",
                    "price": 155000, "stockQuantity": 50
                }, headers=auth)
                stale = 0
                for _ in range(10):
                    r = http_request(base_url, "GET", f"/api/products/{pid}")
                    if r.status != 200 or float(json.loads(r.body)["price"]) != 155000.0:
                        stale += 1
                http_request(base_url, "DELETE", f"/api/products/{pid}", headers=auth)
                results["TC-A2_cache_sync"] = {"pass": stale == 0, "stale_reads": stale, "redis_dbsize": dbsize_after_read}
                print(f"  [TC-A2] Cache invalidation sync (10 reads): stale={stale} -> {'PASS' if stale == 0 else 'FAIL'}")
            else:
                results["TC-A2_cache_sync"] = {"pass": False, "note": f"Could not create test product: HTTP {create.status}"}
        else:
            results["TC-A2_cache_sync"] = {"pass": False, "note": f"Admin login failed: HTTP {login_res.status}"}
    else:
        tc_a2_basic = prod_res.status == 200 and (dbsize_after_read or 0) > 0
        results["TC-A2_cache_sync"] = {
            "pass": tc_a2_basic,
            "redis_dbsize": dbsize_after_read,
            "note": "Verified Redis cache population (set BOOTSTRAP_ADMIN_EMAIL/PASSWORD in .env for write-invalidation check)",
        }
        print(f"  [TC-A2] Redis cache populated (DBSIZE={dbsize_after_read}) -> {'PASS' if tc_a2_basic else 'FAIL'}")

    # TC-A3: Cross-Node JWT Logout Revocation
    email = f"sync_{int(time.time() * 1000)}@example.test"
    password = "Strong@Password123"
    xff = {"X-Forwarded-For": f"198.51.100.{random.randint(10, 200)}"}
    reg = http_request(base_url, "POST", "/api/auth/register", {
        "fullName": "Sync Tester", "email": email, "password": password
    }, headers=xff)
    if reg.status == 201:
        token = json.loads(reg.body)["accessToken"]
        auth = {"Authorization": f"Bearer {token}"}
        before_ok = http_request(base_url, "GET", "/api/users/me", headers=auth).status == 200
        logout_ok = http_request(base_url, "POST", "/api/auth/logout", headers=auth).status == 204
        leaked = sum(1 for _ in range(10) if http_request(base_url, "GET", "/api/users/me", headers=auth).status != 401)
        tc_a3_pass = before_ok and logout_ok and leaked == 0
        results["TC-A3_jwt_logout_sync"] = {"pass": tc_a3_pass, "before_ok": before_ok, "logout_ok": logout_ok, "leaked_tokens": leaked}
        print(f"  [TC-A3] JWT logout sync (10 checks across nodes): leaked={leaked} -> {'PASS' if tc_a3_pass else 'FAIL'}")
    else:
        results["TC-A3_jwt_logout_sync"] = {"pass": False, "note": f"Register failed: HTTP {reg.status}"}
        print(f"  [TC-A3] Register failed: HTTP {reg.status} -> FAIL")

    # TC-A4: Distributed Auth Rate Limit (uses synthetic X-Forwarded-For IP)
    if test_rate_limit:
        synthetic_ip = f"203.0.113.{random.randint(1, 250)}"
        statuses = []
        retry_after = None
        for _ in range(25):
            r = http_request(base_url, "POST", "/api/auth/login",
                             {"email": "nobody@example.test", "password": "WrongPassword123!"},
                             headers={"X-Forwarded-For": synthetic_ip})
            statuses.append(r.status)
            if r.status == 429 and retry_after is None:
                retry_after = r.headers.get("Retry-After")
        first_20_ok = all(s != 429 for s in statuses[:20])
        last_5_limited = all(s == 429 for s in statuses[20:])
        tc_a4_pass = first_20_ok and last_5_limited and retry_after is not None
        results["TC-A4_distributed_rate_limit"] = {
            "pass": tc_a4_pass, "first_20_non_429": first_20_ok,
            "last_5_429": last_5_limited, "retry_after": retry_after
        }
        print(f"  [TC-A4] Distributed rate limit (25 logins): 429_count={statuses.count(429)}, Retry-After={retry_after} -> {'PASS' if tc_a4_pass else 'FAIL'}")

    return results


# ---------------------------------------------------------------------------
# Suite B: End-to-End Concurrent Load & Metrics
# ---------------------------------------------------------------------------
def run_suite_b(base_url: str, env: dict[str, str], workers: int, duration_s: int) -> dict:
    print(f"\n=== Suite B: End-to-End Load ({workers} workers, {duration_s}s) ===")
    # Discover existing product IDs
    prod_res = http_request(base_url, "GET", "/api/products?page=0&size=20")
    product_ids: list[int] = []
    if prod_res.status == 200:
        data = json.loads(prod_res.body)
        items = data.get("items", data.get("content", []))
        product_ids = [item["id"] for item in items if isinstance(item, dict) and "id" in item]

    redis_before = redis_info("stats")
    locks_before = mysql_innodb_locks(env)

    stats_by_ep: dict[str, EndpointStats] = {
        "GET /api/products": EndpointStats(),
        "GET /api/products/{id}": EndpointStats(),
        "GET /api/health": EndpointStats(),
    }
    lock = threading.Lock()
    stop_at = time.perf_counter() + duration_s

    def worker_fn() -> None:
        rng = random.Random()
        while time.perf_counter() < stop_at:
            roll = rng.random()
            if roll < 0.70 or not product_ids:
                ep, path = "GET /api/products", "/api/products?page=0&size=20"
            elif roll < 0.90:
                pid = rng.choice(product_ids)
                ep, path = "GET /api/products/{id}", f"/api/products/{pid}"
            else:
                ep, path = "GET /api/health", "/api/health"
            res = http_request(base_url, "GET", path)
            with lock:
                stats_by_ep[ep].record(res, (200,))

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(worker_fn) for _ in range(workers)]
        for f in futs:
            f.result()
    elapsed = time.perf_counter() - start

    redis_after = redis_info("stats")
    redis_mem = redis_info("memory")
    locks_after = mysql_innodb_locks(env)
    containers = docker_stats_snapshot()

    hits = int(redis_after.get("keyspace_hits", 0)) - int(redis_before.get("keyspace_hits", 0))
    misses = int(redis_after.get("keyspace_misses", 0)) - int(redis_before.get("keyspace_misses", 0))
    hit_rate = round(hits * 100.0 / max(hits + misses, 1), 2)

    all_stats = EndpointStats()
    for ep_stat in stats_by_ep.values():
        all_stats.latencies_ms.extend(ep_stat.latencies_ms)
        all_stats.errors += ep_stat.errors
        for k, v in ep_stat.statuses.items():
            all_stats.statuses[k] = all_stats.statuses.get(k, 0) + v

    summary = {
        "workers": workers,
        "duration_s": round(elapsed, 2),
        "aggregated": all_stats.summary(elapsed),
        "endpoints": {k: v.summary(elapsed) for k, v in stats_by_ep.items()},
        "redis": {
            "hits_delta": hits,
            "misses_delta": misses,
            "hit_rate_pct": hit_rate,
            "used_memory_human": redis_mem.get("used_memory_human", "n/a"),
            "evicted_keys": int(redis_after.get("evicted_keys", 0)),
        },
        "mysql_lock_delta": {k: locks_after.get(k, 0) - locks_before.get(k, 0) for k in locks_after},
        "docker_stats": containers,
    }
    agg = summary["aggregated"]
    print(f"  Aggregated: {agg['count']} reqs, {agg['rps']} RPS, p50={agg['p50_ms']}ms, p95={agg['p95_ms']}ms, errors={agg['error_pct']}%")
    print(f"  Redis: hits={hits}, misses={misses}, hit_rate={hit_rate}%, mem={summary['redis']['used_memory_human']}, evicted={summary['redis']['evicted_keys']}")
    return summary


# ---------------------------------------------------------------------------
# Suite C: High Availability & Failover (Stop api-1 under load)
# ---------------------------------------------------------------------------
def run_suite_c(base_url: str, duration_s: int = 45) -> dict:
    print(f"\n=== Suite C: Failover Test (stop api-1 at t={duration_s // 3}s, start at t={2 * duration_s // 3}s) ===")
    stop_t = duration_s // 3
    start_t = 2 * duration_s // 3

    timeline: list[tuple[float, int, str]] = []
    lock = threading.Lock()
    t0 = time.perf_counter()
    end_t = t0 + duration_s

    def traffic_loop() -> None:
        while time.perf_counter() < end_t:
            now = time.perf_counter() - t0
            r_health = http_request(base_url, "GET", "/api/health", timeout=5.0)
            inst = ""
            if r_health.status == 200:
                try:
                    inst = json.loads(r_health.body).get("instance", "")
                except Exception:
                    pass
            r_prod = http_request(base_url, "GET", "/api/products?page=0&size=20", timeout=5.0)
            with lock:
                timeline.append((now, r_health.status, inst))
                timeline.append((now, r_prod.status, "products"))
            time.sleep(0.05)

    redis_before_kill = redis_dbsize()
    redis_after_kill = None
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(traffic_loop) for _ in range(6)]
            time.sleep(stop_t)
            print("  -> Stopping api-1...")
            run_cmd(["docker", "compose", "stop", "api-1"])
            time.sleep(2)
            redis_after_kill = redis_dbsize()
            time.sleep(max(1, start_t - stop_t - 2))
            print("  -> Starting api-1...")
            run_cmd(["docker", "compose", "start", "api-1"])
            for f in futs:
                f.result()
    finally:
        run_cmd(["docker", "compose", "start", "api-1"])

    total = len(timeline)
    failed = [row for row in timeline if row[1] != 200]
    during_kill = [row for row in timeline if stop_t <= row[0] < start_t]
    during_kill_instances = {}
    for _, status, inst in during_kill:
        if status == 200 and inst in ("api-1", "api-2"):
            during_kill_instances[inst] = during_kill_instances.get(inst, 0) + 1

    err_pct = round(len(failed) * 100.0 / max(total, 1), 2)
    passed = err_pct < 1.0 and during_kill_instances.get("api-2", 0) > 0 and (redis_after_kill or 0) > 0
    result = {
        "pass": passed,
        "total_requests": total,
        "failed_requests": len(failed),
        "error_pct": err_pct,
        "instances_serving_during_outage": during_kill_instances,
        "redis_dbsize_before_kill": redis_before_kill,
        "redis_dbsize_after_kill": redis_after_kill,
    }
    print(f"  Result: total={total}, failed={len(failed)} ({err_pct}%), outage_nodes={during_kill_instances}, redis_keys={redis_before_kill}->{redis_after_kill} -> {'PASS' if passed else 'FAIL'}")
    return result


# ---------------------------------------------------------------------------
# Suite D: Graceful Fallback when Redis is stopped
# ---------------------------------------------------------------------------
def run_suite_d(base_url: str) -> dict:
    print("\n=== Suite D: Redis Graceful Fallback ===")
    prod_status = 0
    health_status = 0
    recovered_keys = None
    try:
        print("  -> Stopping redis...")
        run_cmd(["docker", "compose", "stop", "redis"])
        time.sleep(1)
        health_status = http_request(base_url, "GET", "/api/health").status
        prod_status = http_request(base_url, "GET", "/api/products?page=0&size=20").status
    finally:
        print("  -> Starting redis...")
        run_cmd(["docker", "compose", "start", "redis"])
        for _ in range(15):
            code, out, _ = run_cmd(["docker", "compose", "exec", "-T", "redis", "redis-cli", "ping"])
            if code == 0 and "PONG" in out:
                break
            time.sleep(1)
        http_request(base_url, "GET", "/api/products?page=0&size=20")
        recovered_keys = redis_dbsize()

    passed = health_status == 200 and prod_status == 200 and (recovered_keys or 0) > 0
    result = {
        "pass": passed,
        "health_during_redis_down": health_status,
        "products_during_redis_down": prod_status,
        "redis_dbsize_after_recovery": recovered_keys,
    }
    print(f"  Result: health={health_status}, products={prod_status}, recovered_redis_keys={recovered_keys} -> {'PASS' if passed else 'FAIL'}")
    return result


def write_markdown_report(out_dir: Path, report: dict) -> None:
    lines = [
        "# Báo cáo Kiểm thử Kiến trúc Multi-Instance (Nginx + 2 BE + Redis)",
        "",
        f"- Thời điểm UTC: `{report['timestamp_utc']}`",
        f"- Base URL: `{report['base_url']}`",
        f"- Suites đã chạy: `{', '.join(report['suites'])}`",
        "",
    ]
    if "A" in report["results"]:
        lines.append("## Suite A: Cân bằng tải & Đồng bộ phân tán")
        for k, v in report["results"]["A"].items():
            lines.append(f"- **{k}**: `{'PASS' if v.get('pass') else 'FAIL'}` — `{json.dumps(v, ensure_ascii=False)}`")
        lines.append("")
    if "B" in report["results"]:
        b = report["results"]["B"]
        lines.append("## Suite B: Hiệu năng đầu cuối & Tài nguyên")
        lines.append("| Endpoint | Requests | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |")
        lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for ep, st in b["endpoints"].items():
            lines.append(f"| `{ep}` | {st['count']} | {st['error_pct']} | {st['rps']} | {st['p50_ms']} | {st['p95_ms']} | {st['p99_ms']} |")
        agg = b["aggregated"]
        lines.append(f"| **Aggregated** | **{agg['count']}** | **{agg['error_pct']}** | **{agg['rps']}** | **{agg['p50_ms']}** | **{agg['p95_ms']}** | **{agg['p99_ms']}** |")
        lines.append("")
        lines.append(f"- **Redis:** `hits={b['redis']['hits_delta']}`, `misses={b['redis']['misses_delta']}`, **hit_rate={b['redis']['hit_rate_pct']}%**, `memory={b['redis']['used_memory_human']}`, `evicted={b['redis']['evicted_keys']}`")
        if b["mysql_lock_delta"]:
            lines.append(f"- **MySQL lock delta:** `{json.dumps(b['mysql_lock_delta'])}`")
        if b["docker_stats"]:
            lines.append("")
            lines.append("| Container | CPU% | Memory Usage | Mem% |")
            lines.append("| :--- | ---: | ---: | ---: |")
            for row in b["docker_stats"]:
                lines.append(f"| `{row['container']}` | {row['cpu']} | {row['mem_usage']} | {row['mem_perc']} |")
        lines.append("")
    if "C" in report["results"]:
        c = report["results"]["C"]
        lines.append("## Suite C: High Availability & Failover (Stop `api-1`)")
        lines.append(f"- Kết quả: **`{'PASS' if c['pass'] else 'FAIL'}`** — Tổng `{c['total_requests']}` reqs, lỗi `{c['failed_requests']}` (`{c['error_pct']}%`), node phục vụ lúc outage: `{c['instances_serving_during_outage']}`, Redis keys: `{c['redis_dbsize_before_kill']} → {c['redis_dbsize_after_kill']}`.")
        lines.append("")
    if "D" in report["results"]:
        d = report["results"]["D"]
        lines.append("## Suite D: Redis Graceful Fallback")
        lines.append(f"- Kết quả: **`{'PASS' if d['pass'] else 'FAIL'}`** — Khi tắt Redis: `/api/health`=`{d['health_during_redis_down']}`, `/api/products`=`{d['products_during_redis_down']}`; sau khi bật lại Redis keys=`{d['redis_dbsize_after_recovery']}`.")
        lines.append("")

    (out_dir / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify & benchmark Multi-Instance + Redis architecture.")
    parser.add_argument("--base-url", default="http://127.0.0.1:18081", help="Nginx entrypoint URL")
    parser.add_argument("--suites", default="A,B,C,D", help="Comma-separated suites to run (A,B,C,D)")
    parser.add_argument("--workers", type=int, default=20, help="Concurrent workers for Suite B")
    parser.add_argument("--duration", type=int, default=30, help="Duration in seconds for Suite B")
    parser.add_argument("--failover-duration", type=int, default=45, help="Duration in seconds for Suite C")
    parser.add_argument("--skip-rate-limit", action="store_true", help="Skip TC-A4 rate limit test")
    args = parser.parse_args()

    suites = [s.strip().upper() for s in args.suites.split(",") if s.strip()]
    env = load_dotenv(Path(".env"))
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path("performance/results") / f"{ts}_multi_instance"
    out_dir.mkdir(parents=True, exist_ok=True)

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "base_url": args.base_url,
        "suites": suites,
        "results": {},
    }

    if "A" in suites:
        report["results"]["A"] = run_suite_a(args.base_url, env, not args.skip_rate_limit)
    if "B" in suites:
        report["results"]["B"] = run_suite_b(args.base_url, env, args.workers, args.duration)
    if "C" in suites:
        report["results"]["C"] = run_suite_c(args.base_url, args.failover_duration)
    if "D" in suites:
        report["results"]["D"] = run_suite_d(args.base_url)

    (out_dir / "summary.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    write_markdown_report(out_dir, report)
    print(f"\nSaved report to: {out_dir / 'REPORT.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
