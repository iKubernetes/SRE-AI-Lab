FROM golang:1.26.12 AS builder
WORKDIR /src
COPY upstream.tar.gz /tmp/src.tar.gz
RUN tar -xzf /tmp/src.tar.gz --strip-components=1 && CGO_ENABLED=1 go build -mod=vendor -ldflags="-X main.AppVersion=3.2.6 -X main.GitCommit=63daf1c" -o /orc go/cmd/orchestrator/main.go
FROM debian:trixie-slim
WORKDIR /usr/local/orchestrator
COPY --from=builder /orc ./orchestrator
COPY --from=builder /src/resources ./resources
ENTRYPOINT ["./orchestrator","-config","/etc/orchestrator.conf.json","http"]
