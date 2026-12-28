FROM alpine:3.22
RUN apk add --no-cache keepalived iproute2 curl mariadb-client
COPY start check /usr/local/bin/
RUN chmod 755 /usr/local/bin/start /usr/local/bin/check
ENTRYPOINT ["/usr/local/bin/start"]
