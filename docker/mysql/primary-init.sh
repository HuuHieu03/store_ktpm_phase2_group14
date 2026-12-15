#!/bin/bash
# Runs once, on the primary's first start with an empty data directory (docker-entrypoint-initdb.d).
# Creates the account the replica uses to read the binary log. It is written to the binlog on purpose:
# the replica gets it too, so a promoted replica can serve a new replica without extra setup.
set -eo pipefail
: "${MYSQL_REPLICATION_PASSWORD:?Set MYSQL_REPLICATION_PASSWORD in .env}"
repl_user="${MYSQL_REPLICATION_USER:-repl}"

MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --protocol=socket -uroot <<SQL
CREATE USER IF NOT EXISTS '${repl_user}'@'%' IDENTIFIED BY '${MYSQL_REPLICATION_PASSWORD}';
GRANT REPLICATION SLAVE ON *.* TO '${repl_user}'@'%';
SQL
echo "primary-init: replication user '${repl_user}' ready"
