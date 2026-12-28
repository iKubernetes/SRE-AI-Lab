#!/bin/sh
set -eu
cd /data
if [ ! -s sentinel.conf ]; then
 umask 077
 cat >sentinel.conf <<CFG
port 26379
bind 0.0.0.0
protected-mode no
dir /data
sentinel resolve-hostnames yes
sentinel announce-hostnames yes
sentinel announce-ip $NODE
sentinel monitor mymaster redis1 6379 2
sentinel auth-pass mymaster $PASS
sentinel down-after-milliseconds mymaster 5000
sentinel failover-timeout mymaster 60000
sentinel parallel-syncs mymaster 1
CFG
fi
chown -R redis:redis /data
exec docker-entrypoint.sh redis-server /data/sentinel.conf --sentinel
