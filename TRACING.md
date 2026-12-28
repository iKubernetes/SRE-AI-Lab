# V0.8 · 用一次请求定位调用耗时

## 1. 哪些数据会被采集

| 位置 | 观测方式 | 边界 |
|---|---|---|
| Nginx web1 / web2 | ngx_otel_module 为 /prod-api/ 创建入口 Span，向下游注入 W3C Trace Context，OTLP/gRPC 到 Collector 4317 | 静态页、vip-client、Keepalived 没有独立 Span |
| Spring Boot app1 / app2 | Java Agent 2.14.0 自动记录 HTTP 服务端与 JDBC、Lettuce 客户端调用，通过 OTLP/HTTP 4318 导出 | Redis 与 MySQL 的耗时来自客户端，含网络等待，不能直接当作服务端执行时间 |
| Collector 0.123.0 | 内存限制、批量导出、有限重试，gRPC 向 tempo:4317 发送 | 内存队列可能丢失，停止采集不代表应用停止 |
| Tempo 2.7.2 | 单进程、本地持久卷、保留 24h | 无副本，不提供生产高可用 |
| Prometheus、Loki | 指标沿用抓取机制，Alloy 继续采集容器日志 | 不把 Trace ID 作为指标或 Loki 索引标签 |

默认仅在实验隔离网内使用，内部 OTLP 无 TLS。入口对 API 请求全部采样，新建 Trace，不延续外部 Trace。请用模拟账号和数据。SQL、路径、错误内容等可能进入观测系统。匿名只读探针供教学专用，禁止对公网发布。Trace ID 和请求 ID 是两个不同的 32 位十六进制值，前者标识整条追踪，后者用于核对入口和应用日志。

## 2. 按层验证

在根目录完成 README 中的部署后，执行以下命令。

    curl -fsS http://127.0.0.1:3200/ready
    python3 probe_otlp.py http://127.0.0.1:4318 http://127.0.0.1:3200
    ./lab trace
    ./lab verify

第二条只发送一条合成 Span，服务名 lab-smoke。它验证 Collector 到 Tempo 的数据通路。第三条等同于 ./lab verify trace，实际访问一次 http://127.0.0.1:8080/prod-api/lab/trace 。Java 依次执行 Redis EXISTS 和固定 SQL 查询 lab_probe 中 id=1 的行，无需业务账号，不修改业务数据。仅返回业务码。正常业务也会产生追踪，但不同操作不一定同时访问两种存储。

验收脚本打印 trace_id 和 request_id，然后在约 90 秒内轮询。它检查同一条 Trace 上的 Nginx 入口、Java HTTP 的父子关系、MySQL 和 Redis 调用，并在 Loki 的 web 与 app 日志中分别查找同一对 ID。缺失任一项都会报错。若要单独手动请求，请注意新请求会获得另一对 ID。

    curl -si http://127.0.0.1:8080/prod-api/lab/trace
    ./lab compose nginx exec web1 nginx -t
    ./lab compose otel-collector logs --tail=60
    ./lab compose tempo logs --tail=60

## 3. Grafana 课堂实验

打开 Grafana 的 Explore，选择 Tempo，使用 Trace ID 查询刚才打印的值。也可以选择 TraceQL 查询最近 15 分钟的记录。

    { resource.service.name = "ruoyi-nginx" }
    { resource.service.name = "ruoyi-backend" && duration > 10ms }

展开瀑布图，查看入口 Span 和 Java HTTP Span，再比较 JDBC 和 Redis 调用。关注 service.instance.id 切换。父 Span 已经包含子调用耗时，不能直接把整棵树上的耗时相加。业务代理和连接池也会影响观测结果。

选择 Loki，在下面查询中替换 ID，展开日志行并点击 Tempo 链接。Tempo 的 Span 面板配置了反向查日志的入口，时间范围向两侧各放宽 30 秒。

    {environment="sre08"} |= "替换为完整TraceID"
    {service=~"web1|web2"} | json | uri="/prod-api/lab/trace"
    {service=~"app1|app2"} |= "trace_id="

打开追踪看板 /d/trace08 或在 Prometheus 检查下列指标。连续运行 ./lab trace 数次后再观察变化，速率图需要至少两个采样点。

    up{job=~"tempo|otel-collector"}
    sum by (transport) (rate(otelcol_receiver_accepted_spans_total[2m]))
    sum(rate(otelcol_exporter_sent_spans_total[2m]))
    sum(increase(otelcol_exporter_send_failed_spans_total[5m]))

## 4. 排查顺序

1. 首次启动可能短暂返回 Ingester not ready，待 /ready 成功再运行验收。若持续未就绪，检查 tempo-init 的退出码、卷权限与磁盘。
2. 合成 Span 失败时，检查 Collector 和 Tempo 日志，确认两者在 sre08-obs 上可互访。不要把 Tempo 的接收端口和查询端口混用。
3. 缺少 nginx 或父子关系时，检查 Nginx 模块、/prod-api/ 匹配、traceparent 注入。确认 Collector 已启动后再启动 Nginx。修改模板后重新创建业务容器。
4. 缺少 Java 或数据库调用时，检查 app1 / app2 启动日志中的 Java Agent 版本、连接池和 Sentinel 状态。执行 ./lab verify mysql、./lab verify redis 和 ./lab verify proxysql。数据库错误或 Redis 调用失败可能导致探针提前退出。
5. Tempo 有数据但 Loki 无结果时，检查 Alloy 的 Docker socket、Compose 项目前缀、容器时间和日志中的 trace_id。手工发起请求后要使用该次请求自己的 ID。
6. 进阶练习可在空闲时执行 ./lab failover web 或 ./lab failover db，待 VIP 回归后重新运行 ./lab trace。对比切换前后的 X-Web、X-Backend 和调用延迟，记录业务接口首次成功的时间。一次只做一种故障。
