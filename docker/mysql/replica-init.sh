#!/bin/bash
# Runs once, on the replica's first start with an empty data directory (docker-entrypoint-initdb.d).
# Points the replica at the primary with GTID auto-positioning, so it copies everything the primary has
# ever written (database, application user, tables, rows) and resumes by itself after a restart.
# MySQL 8.4 syntax: CHANGE MASTER TO / START SLAVE no longer exist.
set -eo pipefail
: "${MYSQL_REPLICATION_PASSWORD:?Set MYSQL_REPLICATION_PASSWORD in .env}"

MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --protocol=socket -uroot <<SQL
CHANGE REPLICATION SOURCE TO
  SOURCE_HOST='${REPLICATION_SOURCE_HOST:-mysql}',
  SOURCE_PORT=3306,
  SOURCE_USER='${MYSQL_REPLICATION_USER:-repl}',
  SOURCE_PASSWORD='${MYSQL_REPLICATION_PASSWORD}',
  SOURCE_AUTO_POSITION=1,
  GET_SOURCE_PUBLIC_KEY=1,
  SOURCE_CONNECT_RETRY=5;
-- Persisted, so they hold after the entrypoint restarts the server. Set last: they would block the
-- entrypoint's own setup statements.
SET PERSIST read_only = ON;
SET PERSIST super_read_only = ON;
START REPLICA;
SQL
echo "replica-init: replicating from ${REPLICATION_SOURCE_HOST:-mysql}:3306"
