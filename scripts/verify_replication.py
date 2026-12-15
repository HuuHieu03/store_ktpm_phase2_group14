"""Check the master–slave stack from compose.replication.yaml on a local Docker machine.

    docker compose -f compose.yaml -f compose.replication.yaml up --build -d --wait
    python3 scripts/verify_replication.py [--base-url http://localhost:18081]

Checks, in order: both replication threads run; the replica refuses writes; a write made through the API
shows up on the replica; every table has the same checksum on both servers; a backup taken from the replica
restores into an empty schema with the same checksums.

--failover then rehearses losing the primary while a client keeps writing: kill the primary, promote the
replica, point both backends at it, and report how long writes failed (RTO) and how many acknowledged
writes are missing (RPO). It leaves the stack running on the promoted replica; start over with
`docker compose -f compose.yaml -f compose.replication.yaml down -v`.

Passwords stay inside the containers' environment; they never appear in arguments or output.
"""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid

PROJECT = Path(__file__).resolve().parents[1]
DATABASE = "single_store_team"
TABLES = ("flyway_schema_history", "users", "products", "orders", "order_items", "cart_items",
          "inventory_movements", "idempotency_keys", "order_status_history")
ROOT_SQL = 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql --protocol=tcp -h127.0.0.1 -uroot "$@"'


class Compose:
    def __init__(self, project_name=None, env_file=None):
        self.base = ["docker", "compose"]
        if project_name:
            self.base += ["-p", project_name]
        if env_file:
            self.base += ["--env-file", str(env_file)]
        self.base += ["-f", "compose.yaml", "-f", "compose.replication.yaml"]

    def run(self, *args, env=None, timeout=120, check=True):
        result = subprocess.run([*self.base, *args], cwd=PROJECT, text=True, capture_output=True,
                                timeout=timeout, env={**os.environ, **(env or {})})
        if check and result.returncode != 0:
            raise RuntimeError(f"docker compose {' '.join(args[:3])} failed: {result.stderr.strip()[-400:]}")
        return result

    def sql(self, service, query, vertical=False, check=True):
        """Run `query` as root on `service` ("mysql" or "mysql-replica")."""
        flags = ["-E"] if vertical else ["--batch", "--skip-column-names"]
        result = self.run("exec", "-T", service, "sh", "-c", ROOT_SQL, "sh", *flags, "-e", query, check=False)
        if check and result.returncode != 0:
            raise RuntimeError(f"SQL on {service} failed: {result.stderr.strip()[-400:]}")
        return result.stdout.strip() if result.returncode == 0 else None


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def request(base_url, path, body=None, token=None, timeout=10):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(base_url.rstrip("/") + path, data=data, headers=headers,
                                 method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        return error.code, None
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return 0, None


def register(base_url, email):
    status, _ = request(base_url, "/api/auth/register", {
        "fullName": "Replication check", "email": email, "password": "Repl@" + secrets.token_hex(8)})
    return status


def replica_status(compose):
    raw = compose.sql("mysql-replica", "SHOW REPLICA STATUS", vertical=True)
    status = {}
    for line in raw.splitlines():
        key, sep, value = line.strip().partition(":")
        if sep:
            status[key.strip()] = value.strip()
    return status


def wait_for_replica(compose, timeout=30):
    """Block until the replica has applied everything the primary committed; return the wait in ms."""
    executed = compose.sql("mysql", "SELECT @@GLOBAL.gtid_executed").replace("\n", "")
    started = time.monotonic()
    timed_out = compose.sql("mysql-replica", f"SELECT WAIT_FOR_EXECUTED_GTID_SET('{executed}', {timeout})")
    check(timed_out == "0", f"Replica did not catch up with the primary within {timeout} s")
    return round((time.monotonic() - started) * 1000)


def checksums(compose, service, database):
    tables = ", ".join(f"{database}.{table}" for table in TABLES)
    rows = compose.sql(service, f"CHECKSUM TABLE {tables}")
    return {line.split("\t")[0].split(".", 1)[1]: line.split("\t")[1] for line in rows.splitlines()}


def check_replication(compose):
    status = replica_status(compose)
    check(status.get("Replica_IO_Running") == "Yes" and status.get("Replica_SQL_Running") == "Yes",
          f"Replication threads not running: IO={status.get('Replica_IO_Running')} "
          f"SQL={status.get('Replica_SQL_Running')} {status.get('Last_IO_Error', '')} "
          f"{status.get('Last_SQL_Error', '')}".strip())
    check(status.get("Auto_Position") == "1", "Replica must use GTID auto-positioning")
    print(f"OK  replication running from {status.get('Source_Host')} "
          f"(Seconds_Behind_Source={status.get('Seconds_Behind_Source')})")
    return status


def check_read_only(compose):
    flags = compose.sql("mysql-replica", "SELECT @@GLOBAL.read_only, @@GLOBAL.super_read_only")
    check(flags.split() == ["1", "1"], f"Replica must be read_only and super_read_only, got {flags}")
    result = compose.run("exec", "-T", "mysql-replica", "sh", "-c", ROOT_SQL, "sh",
                         "-e", "CREATE DATABASE replica_write_probe", check=False)
    check(result.returncode != 0 and "super-read-only" in result.stderr,
          "Replica accepted a write; it must refuse writes even from root")
    print("OK  replica refuses writes (super_read_only)")


def check_api_write_reaches_replica(compose, base_url):
    email = f"repl-{uuid.uuid4().hex[:12]}@example.test"
    check(register(base_url, email) == 201, f"Registering through {base_url} failed; is the stack up?")
    acknowledged = time.monotonic()
    query = f"SELECT COUNT(*) FROM {DATABASE}.users WHERE email='{email}'"
    while compose.sql("mysql-replica", query) != "1":
        check(time.monotonic() - acknowledged < 10, "API write did not reach the replica within 10 s")
        time.sleep(0.05)
    visible_ms = round((time.monotonic() - acknowledged) * 1000)
    print(f"OK  API write visible on replica after <= {visible_ms} ms "
          "(upper bound: includes the docker exec round trip)")
    return visible_ms


def check_checksums(compose):
    wait_for_replica(compose)
    primary, replica = checksums(compose, "mysql", DATABASE), checksums(compose, "mysql-replica", DATABASE)
    different = sorted(table for table in TABLES if primary.get(table) != replica.get(table))
    check(not different, f"Tables differ between primary and replica: {different}")
    print(f"OK  {len(TABLES)} tables have identical checksums on primary and replica")
    return primary


def check_backup_restore(compose):
    output = compose.run("exec", "-T", "mysql-backup", "/usr/local/bin/backup.sh", "once").stdout
    match = re.search(r"file=(\S+) bytes=(\d+) seconds=(\d+)", output)
    check(match is not None, f"Backup did not report a file: {output.strip()[-300:]}")
    path, size, dump_seconds = match.group(1), int(match.group(2)), int(match.group(3))
    print(f"OK  backup from replica: {path} ({size} bytes, {dump_seconds} s)")
    # Restored into a scratch schema on the primary with sql_log_bin=0, so nothing reaches the replica.
    scratch = "restore_check_" + secrets.token_hex(4)
    restore = (f'mysql -hmysql -uroot -e "SET SESSION sql_log_bin=0; CREATE DATABASE {scratch}" && '
               f'{{ echo "SET SESSION sql_log_bin=0;"; gunzip -c "$1"; }} | mysql -hmysql -uroot {scratch}')
    started = time.monotonic()
    compose.run("exec", "-T", "mysql-backup", "sh", "-c", restore, "sh", path, timeout=600)
    restore_seconds = round(time.monotonic() - started, 2)
    try:
        restored = checksums(compose, "mysql", scratch)
        source = checksums(compose, "mysql-replica", DATABASE)
        different = sorted(table for table in TABLES if restored.get(table) != source.get(table))
        check(not different, f"Restored tables differ from the replica: {different}")
    finally:
        compose.sql("mysql", f"SET SESSION sql_log_bin=0; DROP DATABASE IF EXISTS {scratch}")
    print(f"OK  backup restores into an empty schema in {restore_seconds} s with identical checksums")
    return {"file": path, "bytes": size, "dump_seconds": dump_seconds, "restore_seconds": restore_seconds}


class Writer(threading.Thread):
    """Registers a new user every `interval` seconds and remembers which ones got 201."""

    def __init__(self, base_url, interval=0.2):
        super().__init__(daemon=True)
        self.base_url, self.interval = base_url, interval
        self.acknowledged, self.failed, self.rate_limited = [], 0, 0
        self.stopped = threading.Event()

    def run(self):
        while not self.stopped.is_set():
            email = f"fo-{uuid.uuid4().hex[:12]}@example.test"
            status = register(self.base_url, email)
            if status == 201:
                self.acknowledged.append((time.monotonic(), email))
            else:
                self.failed += 1
                self.rate_limited += status == 429
            self.stopped.wait(self.interval)


def gtid_count(gtid_set):
    """Number of transactions in a GTID set such as 'uuid:1-5:9,uuid2:3'."""
    total = 0
    for member in gtid_set.replace("\\n", "").replace("\n", "").split(","):
        for interval in member.strip().split(":")[1:]:
            low, _, high = interval.partition("-")
            total += int(high or low) - int(low) + 1
    return total


def promote_replica(compose, timeout=300):
    """Stop fetching from the dead primary, apply the whole relay log, then reset and open for writes.

    RESET REPLICA ALL deletes the relay log: running it while the applier is behind drops transactions
    the primary had already acknowledged (210 orders on the first Kaggle run)."""
    replica = "mysql-replica"
    compose.sql(replica, "STOP REPLICA IO_THREAD")
    received = compose.sql(replica, "SELECT RECEIVED_TRANSACTION_SET "
                                    "FROM performance_schema.replication_connection_status").replace("\\n", "")
    pending = gtid_count(compose.sql(replica, f"SELECT GTID_SUBTRACT('{received}', @@GLOBAL.gtid_executed)"))
    compose.sql(replica, "START REPLICA SQL_THREAD")  # no-op unless the applier had stopped
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        if compose.sql(replica, f"SELECT WAIT_FOR_EXECUTED_GTID_SET('{received}', 1)") == "0":
            break
        # A transaction cut off by the kill is listed as received but can never be applied.
        if "read all relay log" in replica_status(compose).get("Replica_SQL_Running_State", ""):
            break
    compose.sql(replica, "STOP REPLICA")
    unapplied = gtid_count(compose.sql(replica, f"SELECT GTID_SUBTRACT('{received}', @@GLOBAL.gtid_executed)"))
    compose.sql(replica, "RESET REPLICA ALL; SET PERSIST super_read_only = OFF; SET PERSIST read_only = OFF")
    return {"pending_at_promote": pending, "apply_seconds": round(time.monotonic() - started, 2),
            "received_but_unapplied": unapplied}


def rehearse_failover(compose, base_url, replica_lag=0):
    writer = Writer(base_url)
    writer.start()
    time.sleep(5)
    check(writer.acknowledged, "No write succeeded before the failover; is the stack healthy?")
    check(not writer.rate_limited, "Registrations hit the auth rate limit (429), which would distort RTO and RPO; "
                                   "start the stack with AUTH_RATE_LIMIT_ENABLED=false for the rehearsal")
    if replica_lag:
        # Pause the applier so the replica is behind when the primary dies, as under heavy write load.
        compose.sql("mysql-replica", "STOP REPLICA SQL_THREAD")
        print(f"..  replica applier paused for {replica_lag} s (simulated replication lag)")
        time.sleep(replica_lag)
    killed_at = time.monotonic()
    compose.run("kill", "mysql")
    print("..  primary killed (SIGKILL)")
    promotion = promote_replica(compose)
    promoted_at = time.monotonic()
    print(f"..  replica promoted after {round(promoted_at - killed_at, 2)} s: applied "
          f"{promotion['pending_at_promote']} pending transactions in {promotion['apply_seconds']} s")
    # Users acknowledged so far came from the old primary; the register request in flight at the kill fails.
    before = [email for _, email in writer.acknowledged]
    present = set(compose.sql("mysql-replica", f"SELECT email FROM {DATABASE}.users WHERE email LIKE 'fo-%'")
                  .splitlines())
    compose.run("up", "-d", "--no-deps", "--wait", "api-1", "api-2",
                env={"DB_PRIMARY_HOST": "mysql-replica"}, timeout=300)
    # Recreated containers get new addresses; Nginx resolves upstream names only when (re)loaded.
    compose.run("exec", "-T", "nginx", "nginx", "-s", "reload")
    repointed_at = time.monotonic()
    print(f"..  backends recreated on mysql-replica after {round(repointed_at - killed_at, 2)} s")
    deadline = time.monotonic() + 60
    while not any(at > promoted_at for at, _ in writer.acknowledged):
        check(time.monotonic() < deadline, "Writes did not recover within 60 s after repointing")
        time.sleep(0.1)
    time.sleep(3)
    writer.stopped.set()
    writer.join(timeout=15)
    first_after = min(at for at, _ in writer.acknowledged if at > promoted_at)
    lost = [email for email in before if email not in present]
    result = {"rto_seconds": round(first_after - killed_at, 2),
              "promote_seconds": round(promoted_at - killed_at, 2),
              "repoint_seconds": round(repointed_at - killed_at, 2), **promotion,
              "acknowledged_before_kill": len(before), "lost_acknowledged_writes": len(lost),
              "failed_requests": writer.failed, "rate_limited_requests": writer.rate_limited}
    check(not lost, f"{len(lost)} acknowledged writes are missing on the promoted replica")
    print(f"OK  failover: writes back after {result['rto_seconds']} s (RTO), "
          f"0 of {len(before)} acknowledged writes lost (RPO = 0)")
    print("    The stack now runs on the promoted replica. Start over with: "
          "docker compose -f compose.yaml -f compose.replication.yaml down -v")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://localhost:18081")
    parser.add_argument("--project-name", help="docker compose -p, if the stack was started with one")
    parser.add_argument("--env-file", type=Path, help="docker compose --env-file, if not ./.env")
    parser.add_argument("--failover", action="store_true",
                        help="also kill the primary and promote the replica (changes the running stack)")
    parser.add_argument("--replica-lag", type=float, default=0, metavar="SECONDS",
                        help="with --failover: pause the replica's applier this long before the kill, so the "
                             "promotion has a relay log backlog to apply (as under heavy write load)")
    args = parser.parse_args()
    compose = Compose(args.project_name, args.env_file)
    summary = {"replica": {key: value for key, value in check_replication(compose).items()
                           if key in ("Source_Host", "Seconds_Behind_Source", "Auto_Position")}}
    check_read_only(compose)
    summary["api_write_visible_ms"] = check_api_write_reaches_replica(compose, args.base_url)
    check_checksums(compose)
    summary["backup"] = check_backup_restore(compose)
    if args.failover:
        summary["failover"] = rehearse_failover(compose, args.base_url, args.replica_lag)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
