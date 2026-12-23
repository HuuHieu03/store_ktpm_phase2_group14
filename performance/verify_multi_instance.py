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


def reset_auth_rate_limit() -> None:
    """Every request here has the same client address (Nginx ignores what a client claims), so steps share a budget."""
    run_cmd(["docker", "compose", "exec", "-T", "redis", "sh", "-c",
             "redis-cli --scan --pattern 'rate:auth:*' | xargs -r redis-cli DEL"])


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
        reset_auth_rate_limit()
        login_res = http_request(base_url, "POST", "/api/auth/login",
                                 {"email": admin_email, "password": admin_pass})
        if login_res.status == 200:
            token = json.loads(login_res.body)["accessToken"]
            auth = {"Authorization": f"Bearer {token}"}
            sku = f"SYNC-{int(time.time())}"
            create = http_request(base_url, "POST", "/api/products", {
                "sku": sku, "name": "Sync Test", "description": "multi-instance",
                "price": 100000, "stockQuantity": 50
            }, headers=auth)
            if create.status == 201:
                created = json.loads(create.body)
                pid = created["id"]
                http_request(base_url, "GET", f"/api/products/{pid}")  # populate Redis detail cache
                http_request(base_url, "PUT", f"/api/products/{pid}", {
                    "name": "Sync Test Updated", "description": "multi-instance",
                    "price": 155000, "version": created["version"]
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
    reset_auth_rate_limit()
    reg = http_request(base_url, "POST", "/api/auth/register", {
        "fullName": "Sync Tester", "email": email, "password": password
    })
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

    # TC-A4: Distributed Auth Rate Limit; a different X-Forwarded-For on every request must not avoid it
    if test_rate_limit:
        reset_auth_rate_limit()
        statuses = []
        retry_after = None
        for i in range(25):
            r = http_request(base_url, "POST", "/api/auth/login",
                             {"email": "nobody@example.test", "password": "WrongPassword123!"},
                             headers={"X-Forwarded-For": f"203.0.113.{i + 1}"})
            statuses.append(r.status)
            if r.status == 429 and retry_after is None:
                retry_after = r.headers.get("Retry-After")
        reset_auth_rate_limit()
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


def wait_for_service_healthy(service: str, timeout_s: float = 90.0) -> bool:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        code, out, _ = run_cmd(["docker", "compose", "ps", "--format", "{{.Service}}:{{.Health}}"])
        if code == 0:
            for line in out.splitlines():
                if line.strip() == f"{service}:healthy":
                    return True
        time.sleep(1.5)
    return False


def summarize_latencies(values: list[float]) -> dict:
    if not values:
        return {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "max_ms": 0.0}
    s = sorted(values)
    return {
        "count": len(s),
        "p50_ms": round(percentile(s, 50), 2),
        "p95_ms": round(percentile(s, 95), 2),
        "p99_ms": round(percentile(s, 99), 2),
        "max_ms": round(s[-1], 2),
    }


def _compute_max_downtime_s(timeline: list[tuple[float, int, float, str, str]]) -> float:
    ok_times = sorted(row[0] for row in timeline if row[1] == 200)
    if len(ok_times) < 2:
        return 0.0
    max_gap = 0.0
    for prev, curr in zip(ok_times, ok_times[1:]):
        gap = curr - prev
        if gap > max_gap:
            max_gap = gap
    # Only count as real downtime if there was at least one failure in the run.
    has_failure = any(row[1] != 200 for row in timeline)
    return round(max_gap, 2) if has_failure else 0.0


def _run_failover_session(label: str, base_url: str, duration_s: int, workers: int = 8) -> dict:
    stop_t = max(10, duration_s // 4)
    start_t = max(stop_t + 10, duration_s // 2)
    print(f"  [{label}] {workers} workers, {duration_s}s (stop api-1 at t={stop_t}s, start at t={start_t}s)")

    # (elapsed_s, status, latency_ms, endpoint, instance)
    timeline: list[tuple[float, int, float, str, str]] = []
    lock = threading.Lock()
    t0 = time.perf_counter()
    end_t = t0 + duration_s
    start_issued_at: list[float] = []
    first_api1_back_at: list[float] = []

    def traffic_loop() -> None:
        while time.perf_counter() < end_t:
            req_t = time.perf_counter() - t0
            r_health = http_request(base_url, "GET", "/api/health", timeout=4.0)
            inst = ""
            if r_health.status == 200:
                try:
                    inst = json.loads(r_health.body).get("instance", "")
                except Exception:
                    pass
                if start_issued_at and not first_api1_back_at and inst == "api-1":
                    with lock:
                        if not first_api1_back_at:
                            first_api1_back_at.append(time.perf_counter() - start_issued_at[0])
            r_prod = http_request(base_url, "GET", "/api/products?page=0&size=20", timeout=4.0)
            with lock:
                timeline.append((req_t, r_health.status, r_health.latency_ms, "health", inst))
                timeline.append((req_t, r_prod.status, r_prod.latency_ms, "products", ""))
            time.sleep(0.05)

    redis_before_kill = redis_dbsize()
    redis_after_kill = None
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(traffic_loop) for _ in range(workers)]
            time.sleep(stop_t)
            print(f"    -> Stopping api-1...")
            run_cmd(["docker", "compose", "stop", "api-1"])
            time.sleep(2)
            redis_after_kill = redis_dbsize()
            time.sleep(max(1, start_t - (time.perf_counter() - t0)))
            print(f"    -> Starting api-1...")
            start_issued_at.append(time.perf_counter())
            run_cmd(["docker", "compose", "start", "api-1"])
            for f in futs:
                f.result()
    finally:
        run_cmd(["docker", "compose", "start", "api-1"])

    def phase_stats(rows: list[tuple[float, int, float, str, str]]) -> dict:
        errs = sum(1 for r in rows if r[1] != 200)
        lats = [r[2] for r in rows]
        out = summarize_latencies(lats)
        out["errors"] = errs
        out["error_pct"] = round(errs * 100.0 / max(len(rows), 1), 2)
        return out

    p1 = [r for r in timeline if r[0] < stop_t]
    p2 = [r for r in timeline if stop_t <= r[0] < start_t]
    p3 = [r for r in timeline if r[0] >= start_t]

    during_instances: dict[str, int] = {}
    for _, status, _, ep, inst in p2:
        if status == 200 and ep == "health" and inst in ("api-1", "api-2"):
            during_instances[inst] = during_instances.get(inst, 0) + 1

    total = len(timeline)
    failed = sum(1 for r in timeline if r[1] != 200)
    err_pct = round(failed * 100.0 / max(total, 1), 2)
    downtime_s = _compute_max_downtime_s(timeline)
    recovery_s = round(first_api1_back_at[0], 2) if first_api1_back_at else None

    result = {
        "total_requests": total,
        "failed_requests": failed,
        "error_pct": err_pct,
        "downtime_s": downtime_s,
        "api_1_recovery_s": recovery_s,
        "instances_serving_during_outage": during_instances,
        "redis_dbsize_before_kill": redis_before_kill,
        "redis_dbsize_after_kill": redis_after_kill,
        "phases": {
            "phase1_normal": phase_stats(p1),
            "phase2_outage": phase_stats(p2),
            "phase3_recovery": phase_stats(p3),
        },
    }
    print(f"    -> total={total}, failed={failed} ({err_pct}%), downtime={downtime_s}s, recovery={recovery_s}s, p2_p95={result['phases']['phase2_outage']['p95_ms']}ms")
    return result


# ---------------------------------------------------------------------------
# Suite C: A/B High Availability & Failover (1 BE vs 2 BE + Redis)
# ---------------------------------------------------------------------------
def run_suite_c(base_url: str, duration_s: int = 60) -> dict:
    print(f"\n=== Suite C: A/B Failover & Recovery (1 BE vs 2 BE + Redis, {duration_s}s each) ===")
    # Ensure baseline cluster is healthy and cache is populated
    run_cmd(["docker", "compose", "start", "api-1", "api-2"])
    wait_for_service_healthy("api-1")
    wait_for_service_healthy("api-2")
    http_request(base_url, "GET", "/api/products?page=0&size=20")

    # Session A: Single BE (stop api-2 first)
    print("  -> Preparing Session A (1 BE: stopping api-2)...")
    run_cmd(["docker", "compose", "stop", "api-2"])
    time.sleep(2)
    try:
        single_be = _run_failover_session("single_be_1_node", base_url, duration_s)
    finally:
        print("  -> Restoring api-2 for Session B...")
        run_cmd(["docker", "compose", "start", "api-2"])
        wait_for_service_healthy("api-1")
        wait_for_service_healthy("api-2")
        time.sleep(11)  # allow Nginx fail_timeout=10s to clear

    # Session B: Multi BE (api-1 + api-2 + Redis)
    http_request(base_url, "GET", "/api/products?page=0&size=20")
    multi_be = _run_failover_session("multi_be_2_nodes_redis", base_url, duration_s)

    passed = (
        multi_be["error_pct"] < 1.0
        and multi_be["downtime_s"] < 1.0
        and multi_be["instances_serving_during_outage"].get("api-2", 0) > 0
        and (multi_be["redis_dbsize_after_kill"] or 0) > 0
        and single_be["failed_requests"] > multi_be["failed_requests"]
    )
    print(f"  Suite C A/B Result: single_be_failed={single_be['failed_requests']} (downtime={single_be['downtime_s']}s) vs multi_be_failed={multi_be['failed_requests']} (downtime={multi_be['downtime_s']}s) -> {'PASS' if passed else 'FAIL'}")
    return {
        "pass": passed,
        "single_be": single_be,
        "multi_be": multi_be,
    }


# ---------------------------------------------------------------------------
# Suite D: Graceful Fallback when Redis is stopped (with Latency)
# ---------------------------------------------------------------------------
def run_suite_d(base_url: str) -> dict:
    print("\n=== Suite D: Redis Graceful Fallback (with Latency) ===")
    # Baseline with Redis UP (warm cache)
    http_request(base_url, "GET", "/api/products?page=0&size=20")
    baseline_lats = [http_request(base_url, "GET", "/api/products?page=0&size=20").latency_ms for _ in range(30)]
    baseline_stats = summarize_latencies(baseline_lats)

    down_lats: list[float] = []
    down_statuses: dict[int, int] = {}
    login_statuses: dict[int, int] = {}
    health_status = 0
    recovered_keys = None
    try:
        print("  -> Stopping redis...")
        run_cmd(["docker", "compose", "stop", "redis"])
        time.sleep(1)
        health_status = http_request(base_url, "GET", "/api/health").status
        for _ in range(30):
            r = http_request(base_url, "GET", "/api/products?page=0&size=20")
            down_lats.append(r.latency_ms)
            down_statuses[r.status] = down_statuses.get(r.status, 0) + 1
        for i in range(5):
            r = http_request(
                base_url, "POST", "/api/auth/login",
                {"email": "fallback-test@example.test", "password": "WrongPassword123!"},
            )
            login_statuses[r.status] = login_statuses.get(r.status, 0) + 1
    finally:
        print("  -> Starting redis...")
        run_cmd(["docker", "compose", "start", "redis"])
        for _ in range(20):
            code, out, _ = run_cmd(["docker", "compose", "exec", "-T", "redis", "redis-cli", "ping"])
            if code == 0 and "PONG" in out:
                break
            time.sleep(1)
        http_request(base_url, "GET", "/api/products?page=0&size=20")
        recovered_keys = redis_dbsize()

    down_stats = summarize_latencies(down_lats)
    no_500_products = down_statuses.get(200, 0) == 30
    no_500_login = all(code in (401, 429) for code in login_statuses.keys()) and bool(login_statuses)
    passed = health_status == 200 and no_500_products and no_500_login and (recovered_keys or 0) > 0
    result = {
        "pass": passed,
        "health_during_redis_down": health_status,
        "products_baseline": baseline_stats,
        "products_during_redis_down": down_stats,
        "products_status_counts": down_statuses,
        "login_status_counts": login_statuses,
        "redis_dbsize_after_recovery": recovered_keys,
    }
    print(f"  Result: baseline_p50={baseline_stats['p50_ms']}ms vs redis_down_p50={down_stats['p50_ms']}ms (p95={down_stats['p95_ms']}ms), products={down_statuses}, login={login_statuses}, recovered_keys={recovered_keys} -> {'PASS' if passed else 'FAIL'}")
    return result


# ---------------------------------------------------------------------------
# Suite E: Additional Fault Scenarios (MySQL outage & Full BE restart)
# ---------------------------------------------------------------------------
def run_suite_e(base_url: str) -> dict:
    print("\n=== Suite E: Additional Fault Scenarios ===")
    results: dict = {}

    # TC-E1: MySQL outage -> expect clean 500 DATABASE_ERROR (no SQL leak) and recovery
    print("  [TC-E1] Stopping mysql...")
    outage_status = 0
    outage_code = ""
    leaked = False
    recovery_s = None
    post_recovery_login = 0
    try:
        run_cmd(["docker", "compose", "stop", "mysql"])
        time.sleep(2)
        r = http_request(
            base_url, "POST", "/api/auth/login",
            {"email": "db-down@example.test", "password": "WrongPassword123!"},
            timeout=10.0,
        )
        outage_status = r.status
        try:
            body = json.loads(r.body)
            outage_code = body.get("code", "")
        except Exception:
            outage_code = ""
        low = r.body.lower()
        leaked = any(tok in low for tok in ("jdbc:", "sqlsyntax", "select ", "hikaripool", "exception"))
    finally:
        print("  [TC-E1] Starting mysql...")
        t_start = time.perf_counter()
        run_cmd(["docker", "compose", "start", "mysql"])
        wait_for_service_healthy("mysql", timeout_s=90)
        for _ in range(30):
            reset_auth_rate_limit()
            r_rec = http_request(
                base_url, "POST", "/api/auth/login",
                {"email": "db-up@example.test", "password": "WrongPassword123!"},
            )
            post_recovery_login = r_rec.status
            if r_rec.status == 401:
                recovery_s = round(time.perf_counter() - t_start, 2)
                break
            time.sleep(1.0)

    e1_pass = outage_status == 500 and outage_code == "DATABASE_ERROR" and not leaked and post_recovery_login == 401
    results["TC-E1_mysql_outage"] = {
        "pass": e1_pass,
        "outage_status": outage_status,
        "outage_code": outage_code,
        "leaked_internal_details": leaked,
        "recovery_s": recovery_s,
        "post_recovery_login_status": post_recovery_login,
    }
    print(f"  [TC-E1] MySQL outage: status={outage_status}, code={outage_code}, leaked={leaked}, recovery={recovery_s}s -> {'PASS' if e1_pass else 'FAIL'}")

    # TC-E2: Restart BOTH BE instances while Redis stays up -> cache must survive
    http_request(base_url, "GET", "/api/products?page=0&size=20")
    dbsize_before = redis_dbsize()
    print(f"  [TC-E2] Restarting api-1 and api-2 (Redis DBSIZE before={dbsize_before})...")
    run_cmd(["docker", "compose", "restart", "api-1", "api-2"])
    wait_for_service_healthy("api-1", timeout_s=90)
    wait_for_service_healthy("api-2", timeout_s=90)
    dbsize_after = redis_dbsize()
    e2_pass = (dbsize_before or 0) > 0 and (dbsize_after or 0) >= (dbsize_before or 0)
    results["TC-E2_restart_all_be_cache_survives"] = {
        "pass": e2_pass,
        "redis_dbsize_before": dbsize_before,
        "redis_dbsize_after": dbsize_after,
    }
    print(f"  [TC-E2] Cache survives full BE restart: {dbsize_before} -> {dbsize_after} -> {'PASS' if e2_pass else 'FAIL'}")
    return results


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
        s, m = c["single_be"], c["multi_be"]
        lines.append(f"## Suite C: Đối chứng A/B Failover & Recovery — `{'PASS' if c['pass'] else 'FAIL'}`")
        lines.append("| Chỉ số | Phiên A: 1 BE (`api-1`) | Phiên B: 2 BE + Redis |")
        lines.append("| :--- | :---: | :---: |")
        lines.append(f"| **Tổng requests / Lỗi (%)** | {s['total_requests']} / **{s['failed_requests']} ({s['error_pct']}%)** | {m['total_requests']} / **{m['failed_requests']} ({m['error_pct']}%)** |")
        lines.append(f"| **Service Downtime (s)** | **{s['downtime_s']}s** | **{m['downtime_s']}s** |")
        lines.append(f"| **`api-1` Recovery Time (s)** | {s['api_1_recovery_s']}s | {m['api_1_recovery_s']}s |")
        lines.append(f"| **Pha 1 Normal (`p50 / p95 / max`)** | {s['phases']['phase1_normal']['p50_ms']} / {s['phases']['phase1_normal']['p95_ms']} / {s['phases']['phase1_normal']['max_ms']} ms | {m['phases']['phase1_normal']['p50_ms']} / {m['phases']['phase1_normal']['p95_ms']} / {m['phases']['phase1_normal']['max_ms']} ms |")
        lines.append(f"| **Pha 2 Outage (`p50 / p95 / max`, lỗi)** | {s['phases']['phase2_outage']['p50_ms']} / {s['phases']['phase2_outage']['p95_ms']} / {s['phases']['phase2_outage']['max_ms']} ms ({s['phases']['phase2_outage']['error_pct']}%) | {m['phases']['phase2_outage']['p50_ms']} / {m['phases']['phase2_outage']['p95_ms']} / {m['phases']['phase2_outage']['max_ms']} ms ({m['phases']['phase2_outage']['error_pct']}%) |")
        lines.append(f"| **Pha 3 Recovery (`p50 / p95 / max`)** | {s['phases']['phase3_recovery']['p50_ms']} / {s['phases']['phase3_recovery']['p95_ms']} / {s['phases']['phase3_recovery']['max_ms']} ms | {m['phases']['phase3_recovery']['p50_ms']} / {m['phases']['phase3_recovery']['p95_ms']} / {m['phases']['phase3_recovery']['max_ms']} ms |")
        lines.append(f"| **Redis keys (trước → sau kill)** | {s['redis_dbsize_before_kill']} → {s['redis_dbsize_after_kill']} | {m['redis_dbsize_before_kill']} → {m['redis_dbsize_after_kill']} |")
        lines.append("")
    if "D" in report["results"]:
        d = report["results"]["D"]
        b_st, dn_st = d["products_baseline"], d["products_during_redis_down"]
        lines.append(f"## Suite D: Redis Graceful Fallback & Latency — `{'PASS' if d['pass'] else 'FAIL'}`")
        lines.append(f"- Baseline `/api/products` (Redis UP, 30 reqs): `p50={b_st['p50_ms']}ms`, `p95={b_st['p95_ms']}ms`, `max={b_st['max_ms']}ms`")
        lines.append(f"- Khi Redis DOWN: `/api/health={d['health_during_redis_down']}`, `/api/products` (`{d['products_status_counts']}`): `p50={dn_st['p50_ms']}ms`, `p95={dn_st['p95_ms']}ms`, `max={dn_st['max_ms']}ms`; `/api/auth/login` (`{d['login_status_counts']}`)")
        lines.append(f"- Sau khi bật lại Redis: `keys={d['redis_dbsize_after_recovery']}`")
        lines.append("")
    if "E" in report["results"]:
        lines.append("## Suite E: Kịch bản sự cố bổ sung")
        for k, v in report["results"]["E"].items():
            lines.append(f"- **{k}**: `{'PASS' if v.get('pass') else 'FAIL'}` — `{json.dumps(v, ensure_ascii=False)}`")
        lines.append("")

    (out_dir / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify & benchmark Multi-Instance + Redis architecture.")
    parser.add_argument("--base-url", default="http://127.0.0.1:18081", help="Nginx entrypoint URL")
    parser.add_argument("--suites", default="A,B,C,D,E", help="Comma-separated suites to run (A,B,C,D,E)")
    parser.add_argument("--workers", type=int, default=20, help="Concurrent workers for Suite B")
    parser.add_argument("--duration", type=int, default=30, help="Duration in seconds for Suite B")
    parser.add_argument("--failover-duration", type=int, default=60, help="Duration in seconds per session for Suite C")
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
    if "E" in suites:
        report["results"]["E"] = run_suite_e(args.base_url)

    (out_dir / "summary.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    write_markdown_report(out_dir, report)
    print(f"\nSaved report to: {out_dir / 'REPORT.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
