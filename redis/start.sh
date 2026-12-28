#!/bin/sh
set -eu
cd /data
if [ ! -s redis.conf ]; then
 umask 077
 cat >redis.conf <<CFG
bind 0.0.0.0
dir /data
appendonly yes
requirepass $PASS
masterauth $PASS
replica-announce-ip $NODE
CFG
 if [ "$NODE" != redis1 ]; then echo 'replicaof redis1 6379' >>redis.conf; fi
fi
chown -R redis:redis /data
exec docker-entrypoint.sh redis-server /data/redis.conf
