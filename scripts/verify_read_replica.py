"""Check that public catalog reads use the replica safely (spec L9 part 2) on the local Docker stack.

    # .env: AUTH_RATE_LIMIT_ENABLED=false (AC-3 registers and logs in 100 times)
    docker compose -f compose.yaml -f compose.replication.yaml up --build -d --wait
    python3 scripts/verify_read_replica.py [--base-url http://localhost:18081] [--trials 100]

Acceptance criteria of specs/L9-read-replica/spec.md, in order:
  AC-1  catalog reads that miss the cache run on the replica (statement counts per server)
  AC-2  with the replica's applier stopped, an order is visible right after it was placed
  AC-3  same, for register -> login and for cart updates
  AC-4  same, an order placed right after an admin price change uses the new price and stock
  AC-6  after an admin price change, every catalog read shows the new price within 1 s,
        with the replica healthy and with its applier stopped
  AC-5  with the replica container stopped, catalog reads still answer 200

The script registers its own users and promotes one to ADMIN with SQL on the primary. It stops and restarts
the replica's applier and container, and always leaves replication running when it exits.
"""
import argparse
import json
from pathlib import Path
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_replication import Compose, DATABASE, check  # noqa: E402

PRODUCT_DIGESTS = ("SELECT COALESCE(SUM(COUNT_STAR), 0) FROM performance_schema.events_statements_summary_by_digest "
                   "WHERE SCHEMA_NAME = '%s' AND DIGEST_TEXT LIKE 'SELECT%%products%%' "
                   "AND DIGEST_TEXT NOT LIKE '%%FOR UPDATE%%'" % DATABASE)
STALENESS_LIMIT_MS = 1000


def call(base_url, method, path, body=None, token=None, headers=None, timeout=10):
    """(status, parsed JSON or None, milliseconds)."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(base_url.rstrip("/") + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", **(headers or {}),
                                              **({"Authorization": "Bearer " + token} if token else {})})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None, (time.monotonic() - started) * 1000
    except urllib.error.HTTPError as error:
        raw = error.read()
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = None
        return error.code, parsed, (time.monotonic() - started) * 1000
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return 0, None, (time.monotonic() - started) * 1000


def summarize(latencies):
    ordered = sorted(latencies)
    return {"max_ms": round(ordered[-1]), "p95_ms": round(ordered[int(0.95 * (len(ordered) - 1))])} if ordered else {}


class Store:
    """Users and a product of this run, created through the API."""

    def __init__(self, base_url, compose):
        self.base_url, self.compose = base_url, compose
        self.admin = self.customer("ADMIN")
        status, product, _ = self.call("POST", "/api/products", {
            "sku": "RR-" + secrets.token_hex(4).upper(), "name": "Read replica check",
            "description": "verify_read_replica.py", "price": 100000, "stockQuantity": 100000}, self.admin)
        check(status == 201, f"Creating the test product failed with {status}")
        self.product = product

    def call(self, method, path, body=None, token=None, headers=None):
        return call(self.base_url, method, path, body, token, headers)

    def register(self):
        email = f"rr-{uuid.uuid4().hex[:12]}@example.test"
        password = "Rr@" + secrets.token_hex(10)
        status, _, _ = self.call("POST", "/api/auth/register",
                                 {"fullName": "Read replica check", "email": email, "password": password})
        return status, email, password

    def login(self, email, password):
        return self.call("POST", "/api/auth/login", {"email": email, "password": password})

    def customer(self, role="CUSTOMER"):
        status, email, password = self.register()
        check(status == 201, f"Register failed with {status}"
              + ("; set AUTH_RATE_LIMIT_ENABLED=false in .env and recreate the stack" if status == 429 else ""))
        if role == "ADMIN":
            self.compose.sql("mysql", f"UPDATE {DATABASE}.users SET role = 'ADMIN' WHERE email = '{email}'")
        status, body, _ = self.login(email, password)
        check(status == 200, f"Login failed with {status}")
        return body["accessToken"]

    def order(self, token, product_id, idempotency_key=None):
        return self.call("POST", "/api/orders", {
            "recipientName": "Read replica", "recipientPhone": "0901234567", "shippingAddress": "1 Kiểm thử",
            "items": [{"productId": product_id, "quantity": 1}]}, token,
            {"Idempotency-Key": idempotency_key or uuid.uuid4().hex})

    def set_price(self, price):
        # From the primary: the API may answer from a replica that is behind.
        version = int(self.compose.sql("mysql", f"SELECT version FROM {DATABASE}.products "
                                                f"WHERE id = {self.product['id']}"))
        status, body, _ = self.call("PUT", f"/api/products/{self.product['id']}", {
            "name": self.product["name"], "description": self.product["description"], "price": price,
            "version": version}, self.admin)
        check(status == 200, f"Admin price change failed with {status}")
        return body


class ReplicaApplierStopped:
    """`with` block during which the replica receives but does not apply changes (replication lag)."""

    def __init__(self, compose):
        self.compose = compose

    def __enter__(self):
        self.compose.sql("mysql-replica", "STOP REPLICA SQL_THREAD")
        time.sleep(1.5)   # let the API see the lag (it is told every 200 ms)
        return self

    def __exit__(self, *exc):
        self.compose.sql("mysql-replica", "START REPLICA SQL_THREAD")
        return False


def product_selects(compose):
    return {server: int(compose.sql(server, PRODUCT_DIGESTS)) for server in ("mysql", "mysql-replica")}


def check_catalog_reads_on_replica(store, compose, reads):
    """AC-1."""
    for server in ("mysql", "mysql-replica"):
        compose.sql(server, "TRUNCATE performance_schema.events_statements_summary_by_digest")
    run = secrets.token_hex(3)
    failed = 0
    for i in range(reads):
        # A new keyword every time, so the page cache never answers.
        status, _, _ = store.call("GET", f"/api/products/search?q=rr{run}{i}&page=0&size=5")
        failed += status != 200
    status, _, _ = store.call("GET", f"/api/products/{store.product['id']}")
    failed += status != 200
    counts = product_selects(compose)
    share = counts["mysql-replica"] / max(1, sum(counts.values()))
    check(failed == 0, f"{failed} catalog reads failed")
    check(share >= 0.9, f"Only {share:.0%} of catalog SELECTs ran on the replica: {counts}")
    print(f"OK  AC-1 catalog reads on the replica: {counts['mysql-replica']} SELECTs on the replica, "
          f"{counts['mysql']} on the primary ({share:.1%})")
    return {"selects": counts, "replica_share": round(share, 4)}


def check_read_your_writes(store, compose, trials):
    """AC-2, AC-3, AC-4 with the replica's applier stopped."""
    customer = store.customer()
    result = {}
    with ReplicaApplierStopped(compose):
        missing = 0
        for _ in range(trials):
            status, order, _ = store.order(customer, store.product["id"])
            check(status != 409, "Order refused with 409: start the backends with ORDER_MAX_PENDING=1000000, "
                                 "one customer places every order of this check")
            check(status == 201, f"Order failed with {status}")
            s1, page, _ = store.call("GET", "/api/orders/me?page=0&size=5", token=customer)
            s2, detail, _ = store.call("GET", f"/api/orders/{order['id']}", token=customer)
            listed = s1 == 200 and any(item["id"] == order["id"] for item in page["items"])
            missing += not (listed and s2 == 200 and detail["id"] == order["id"])
        check(missing == 0, f"AC-2: {missing} of {trials} orders were not visible right after placing them")
        print(f"OK  AC-2 {trials}/{trials} orders visible right after placing them (replica applier stopped)")
        result["ac2_orders_missing"] = missing

        failed_logins = 0
        for _ in range(trials):
            status, email, password = store.register()
            check(status == 201, f"Register failed with {status}"
                  + ("; set AUTH_RATE_LIMIT_ENABLED=false in .env" if status == 429 else ""))
            failed_logins += store.login(email, password)[0] != 200
        wrong_carts = 0
        for i in range(trials):
            quantity = 1 + i % 3
            store.call("PUT", f"/api/cart/items/{store.product['id']}", {"quantity": quantity}, customer)
            status, lines, _ = store.call("GET", "/api/cart", token=customer)
            wrong_carts += not (status == 200 and any(line["productId"] == store.product["id"]
                                                      and line["quantity"] == quantity for line in lines))
        check(failed_logins == 0, f"AC-3: {failed_logins} of {trials} logins failed right after registering")
        check(wrong_carts == 0, f"AC-3: {wrong_carts} of {trials} cart reads missed the update just made")
        print(f"OK  AC-3 {trials}/{trials} logins right after register, {trials}/{trials} carts up to date")
        result.update(ac3_failed_logins=failed_logins, ac3_wrong_carts=wrong_carts)
        store.call("DELETE", "/api/cart", token=customer)

        wrong = 0
        for i in range(10):
            price = 200000 + i * 1000
            store.set_price(price)
            before = int(compose.sql("mysql", f"SELECT stock_quantity FROM {DATABASE}.products "
                                              f"WHERE id = {store.product['id']}"))
            status, order, _ = store.order(customer, store.product["id"])
            after = int(compose.sql("mysql", f"SELECT stock_quantity FROM {DATABASE}.products "
                                             f"WHERE id = {store.product['id']}"))
            unit = float(order["items"][0]["unitPrice"]) if status == 201 else None
            wrong += not (status == 201 and unit == price and after == before - 1)
        check(wrong == 0, f"AC-4: {wrong} of 10 orders did not use the new price and stock")
        print("OK  AC-4 10/10 orders placed right after a price change used the new price and stock")
        result["ac4_wrong_orders"] = wrong
    return result


def measure_price_visibility(store, rounds):
    """Milliseconds until every catalog read shows each new price, reading through Nginx (both backends)."""
    waits, stale_after = [], 0
    for i in range(rounds):
        price = 300000 + secrets.randbelow(10 ** 6)
        store.set_price(price)
        changed_at = time.monotonic()
        seen_at = None
        while time.monotonic() - changed_at < 3:
            status, product, _ = store.call("GET", f"/api/products/{store.product['id']}")
            if status == 200 and float(product["price"]) == price:
                seen_at = seen_at or time.monotonic()
                if time.monotonic() - seen_at > 0.3:
                    break                       # stayed new for 300 ms of reads on both backends
            elif seen_at is not None:
                stale_after += 1                # went back to an old price: a stale cache entry
                seen_at = None
            time.sleep(0.01)
        waits.append((seen_at - changed_at) * 1000 if seen_at else 3000)
    return waits, stale_after


def check_staleness(store, compose, rounds):
    """AC-6, healthy replica and stopped applier."""
    result = {}
    waits, stale = measure_price_visibility(store, rounds)
    result["healthy"] = {"rounds": rounds, "stale_reads_after_seen": stale, **summarize(waits)}
    with ReplicaApplierStopped(compose):
        waits_paused, stale_paused = measure_price_visibility(store, rounds)
    result["applier_stopped"] = {"rounds": rounds, "stale_reads_after_seen": stale_paused, **summarize(waits_paused)}
    worst = max(waits + waits_paused)
    check(worst < STALENESS_LIMIT_MS and stale + stale_paused == 0,
          f"AC-6: new price visible after up to {round(worst)} ms (limit {STALENESS_LIMIT_MS}), "
          f"{stale + stale_paused} reads went back to an old price")
    print(f"OK  AC-6 new price visible within {round(max(waits))} ms (healthy replica) and "
          f"{round(max(waits_paused))} ms (applier stopped); limit {STALENESS_LIMIT_MS} ms")
    return result


def check_replica_down(store, compose, reads):
    """AC-5."""
    compose.run("stop", "mysql-replica", timeout=120)
    try:
        run = secrets.token_hex(3)
        statuses, latencies = [], []
        for i in range(reads):
            path = (f"/api/products/search?q=down{run}{i}&page=0&size=5" if i % 2 == 0
                    else f"/api/products/{store.product['id']}")
            status, _, ms = store.call("GET", path)
            statuses.append(status)
            latencies.append(ms)
        failed = sum(status != 200 for status in statuses)
        check(failed == 0, f"AC-5: {failed} of {reads} catalog reads failed with the replica stopped")
        print(f"OK  AC-5 {reads}/{reads} catalog reads answered 200 with the replica stopped "
              f"(max {round(max(latencies))} ms)")
        return {"reads": reads, "failed": failed, **summarize(latencies)}
    finally:
        compose.run("start", "mysql-replica", timeout=120)
        compose.run("up", "-d", "--wait", "mysql-replica", timeout=300)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://localhost:18081")
    parser.add_argument("--project-name", help="docker compose -p, if the stack was started with one")
    parser.add_argument("--env-file", type=Path, help="docker compose --env-file, if not ./.env")
    parser.add_argument("--trials", type=int, default=100)
    parser.add_argument("--staleness-rounds", type=int, default=20)
    args = parser.parse_args()
    compose = Compose(args.project_name, args.env_file)
    store = Store(args.base_url, compose)
    summary = {"ac1": check_catalog_reads_on_replica(store, compose, 200)}
    summary.update(check_read_your_writes(store, compose, args.trials))
    summary["ac6"] = check_staleness(store, compose, args.staleness_rounds)
    summary["ac5"] = check_replica_down(store, compose, 100)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
