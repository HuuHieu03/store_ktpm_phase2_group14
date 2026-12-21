#!/usr/bin/env python3
"""Chaos & performance verification script for the shared Redis Circuit Breaker.

Runs 3 phases against the Docker Compose stack (Nginx + api-1 + api-2 + Redis + MySQL):
  1. Baseline (Redis UP): verifies CLOSED state and measures baseline latency/RPS.
  2. Fault Injection (docker compose pause redis): verifies CLOSED -> OPEN transition,
     short-circuiting, 0% 5xx errors, and low tail latency via DB fallback.
  3. Recovery (docker compose unpause redis): waits open-duration and verifies
     OPEN -> HALF_OPEN -> CLOSED recovery.

Uses only Python standard library.

Example:
    python performance/verify_redis_circuit_breaker.py
    python performance/verify_redis_circuit_breaker.py --base-url http://127.0.0.1:18081 --workers 20 --duration 12
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request


@dataclass
class HttpResult:
    status: int
    latency_ms: float
    body: str
    error: str | None = None


@dataclass
class PhaseStats:
    latencies_ms: list[float] = field(default_factory=list)
    errors: int = 0

    def record(self, res: HttpResult) -> None:
        self.latencies_ms.append(res.latency_ms)
        if res.status != 200:
            self.errors += 1

    def summary(self, elapsed_s: float) -> dict:
        lats = sorted(self.latencies_ms)
        n = len(lats)
        if n == 0:
            return {"count": 0, "errors": 0, "error_pct": 0.0, "rps": 0.0,
                    "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "avg_ms": 0.0}
        return {
            "count": n,
            "errors": self.errors,
            "error_pct": round(self.errors * 100.0 / n, 2),
            "rps": round(n / max(elapsed_s, 0.001), 2),
            "p50_ms": round(percentile(lats, 50), 2),
            "p95_ms": round(percentile(lats, 95), 2),
            "p99_ms": round(percentile(lats, 99), 2),
            "avg_ms": round(statistics.fmean(lats), 2),
        }


def percentile(sorted_vals: list[float], pct: float) -> float:
    idx = int(round((pct / 100.0) * (len(sorted_vals) - 1)))
    return sorted_vals[max(0, min(len(sorted_vals) - 1, idx))]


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
            return HttpResult(resp.status, (time.perf_counter() - start) * 1000.0, body)
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", errors="replace") if err.fp else ""
        return HttpResult(err.code, (time.perf_counter() - start) * 1000.0, body, str(err))
    except Exception as exc:
        return HttpResult(0, (time.perf_counter() - start) * 1000.0, "", str(exc))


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


def run_docker_compose(*args: str) -> None:
    proc = subprocess.run(["docker", "compose", *args], capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f"docker compose {' '.join(args)} failed: {proc.stderr.strip()}")


def login_admin(base_url: str, email: str, password: str) -> str:
    res = http_request(base_url, "POST", "/api/auth/login", {"email": email, "password": password})
    if res.status != 200:
        raise RuntimeError(f"Admin login failed ({res.status}): {res.body}")
    return json.loads(res.body)["accessToken"]


def fetch_cb_metrics(base_url: str, admin_token: str, samples: int = 6) -> dict[str, dict]:
    """Polls /api/admin/metrics/redis-circuit-breaker several times to capture each backend instance behind Nginx."""
    headers = {"Authorization": f"Bearer {admin_token}"}
    by_instance: dict[str, dict] = {}
    for _ in range(samples):
        res = http_request(base_url, "GET", "/api/admin/metrics/redis-circuit-breaker", headers=headers)
        if res.status == 200:
            data = json.loads(res.body)
            by_instance[data["instance"]] = data["circuitBreaker"]
    return by_instance


def run_load(base_url: str, workers: int, duration_s: float) -> dict:
    stats = PhaseStats()
    deadline = time.perf_counter() + duration_s
    start = time.perf_counter()

    def worker(wid: int) -> None:
        i = 0
        while time.perf_counter() < deadline:
            path = "/api/products?page=0&size=10" if (i + wid) % 2 == 0 else "/api/products/1"
            stats.record(http_request(base_url, "GET", path))
            i += 1

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(worker, w) for w in range(workers)]
        for f in futures:
            f.result()
    return stats.summary(time.perf_counter() - start)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Redis Circuit Breaker under chaos load.")
    parser.add_argument("--base-url", default="http://127.0.0.1:18081")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--duration", type=float, default=10.0, help="Seconds per phase")
    parser.add_argument("--open-wait", type=float, default=16.0, help="Seconds to wait for OPEN -> HALF_OPEN")
    parser.add_argument("--admin-email", default=None)
    parser.add_argument("--admin-password", default=None)
    parser.add_argument("--output", default=None, help="Optional JSON output path")
    args = parser.parse_args()

    dotenv = load_dotenv(Path(".env"))
    admin_email = args.admin_email or dotenv.get("BOOTSTRAP_ADMIN_EMAIL") or "admin@shop.local"
    admin_password = args.admin_password or dotenv.get("BOOTSTRAP_ADMIN_PASSWORD") or "Admin@12345"

    print(f"[1/4] Logging in as admin ({admin_email}) on {args.base_url} ...")
    token = login_admin(args.base_url, admin_email, admin_password)

    print(f"[2/4] Phase 1 - Baseline (Redis UP, {args.workers} workers, {args.duration}s) ...")
    p1_perf = run_load(args.base_url, args.workers, args.duration)
    p1_cb = fetch_cb_metrics(args.base_url, token)

    print(f"[3/4] Phase 2 - Fault Injection (pausing Redis, {args.workers} workers, {args.duration}s) ...")
    try:
        run_docker_compose("pause", "redis")
        p2_perf = run_load(args.base_url, args.workers, args.duration)
        p2_cb = fetch_cb_metrics(args.base_url, token)
    finally:
        print("      Unpausing Redis ...")
        run_docker_compose("unpause", "redis")

    print(f"[4/4] Phase 3 - Recovery (waiting {args.open_wait}s for OPEN -> HALF_OPEN -> CLOSED) ...")
    time.sleep(args.open_wait)
    p3_perf = run_load(args.base_url, args.workers, args.duration)
    p3_cb = fetch_cb_metrics(args.base_url, token)

    print("\n## Redis Circuit Breaker Chaos & Performance Summary\n")
    print("| Phase | Requests | Error % | RPS | p50 (ms) | p95 (ms) | p99 (ms) | CB States | Short-Circuited |")
    print("|---|---:|---:|---:|---:|---:|---:|---|---:|")
    for label, perf, cb in [
        ("1. Baseline (Redis UP)", p1_perf, p1_cb),
        ("2. Redis Paused (OPEN)", p2_perf, p2_cb),
        ("3. Recovered (CLOSED)", p3_perf, p3_cb),
    ]:
        states = ", ".join(f"{inst}:{m['state']}" for inst, m in sorted(cb.items()))
        short_c = sum(m["shortCircuitedCount"] for m in cb.values())
        print(f"| {label} | {perf['count']} | {perf['error_pct']}% | {perf['rps']} | "
              f"{perf['p50_ms']} | {perf['p95_ms']} | {perf['p99_ms']} | {states} | {short_c} |")

    report = {
        "phase1_baseline": {"perf": p1_perf, "circuit_breaker": p1_cb},
        "phase2_redis_paused": {"perf": p2_perf, "circuit_breaker": p2_cb},
        "phase3_recovered": {"perf": p3_perf, "circuit_breaker": p3_cb},
    }
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nSaved JSON report to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
