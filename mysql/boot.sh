#!/bin/bash
set -eu
if [ -d /var/lib/mysql/mysql ]; then
 set -- "$@" --super-read-only=ON
fi
exec docker-entrypoint.sh "$@"
