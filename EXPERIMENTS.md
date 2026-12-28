# V0.8 · 从可观测性到可重复的故障实验

目标是回答三个不同的问题：控制器做了什么，业务请求经历了什么，告警系统看到了什么。三者分别由 events.jsonl、requests.jsonl、alerts.jsonl 保存。原始事件可以用作后续标注的依据，默认标签状态为 pending_review。

## 1. 运行条件与入口

用独立 Linux 实验机，准备可丢弃的模拟数据和快照。执行前确保 ./lab verify、./lab topology 正常，Docker、主机和采集系统时钟一致。先读 README.md 的网络、权限、持久化和异步复制说明。禁止指向生产系统。采用新的 sre09 项目名，数据库和 Web 默认网段分别为 172.29.212.0/24、172.29.213.0/24。不能直接套用上一版的 .env 或数据目录。

    ./lab verify events
    ./lab experiment run baseline --before 10 --hold 20 --after 10 --rps 2
    ./lab experiment list

无需安装 Locust 或外部 Python 包。流量端是单线程 Python 标准库客户端，仅从本机访问 Web VIP 转发器的 /prod-api/lab/trace。该请求固定执行 Redis 和 MySQL 只读操作，成功条件是 HTTP 200 且业务码为 200。不会登录、写业务表、跟随重定向或接收任意目标 URL。它测量低频可用性，不能据此推算系统吞吐上限。

控制器只在本机命令行执行，复用已有 lab 切换流程。事件容器不挂载 Docker socket，不接受故障执行命令。实验运行前事件服务必须健康。运行中若事件服务短暂离线，控制器继续尝试恢复，本地时间线优先写入，run.json 记录 recorder_errors。请确保磁盘空间充足。

## 2. 场景

| 命令后缀 | 动作 | 主要验收 |
|---|---|---|
| baseline | 不操作容器 | 作为正常对照 |
| app | 停止并恢复 app1，默认保持 65 秒 | 两个应用直接探测及 VIP 请求恢复 |
| web | 暂停当前持有 Web VIP 的 Nginx | VIP 迁移、请求通过、原节点回归 |
| db | 暂停当前持有 DB VIP 的 ProxySQL | 写组访问及两代理路由复核 |
| redis | 暂停 Redis 主节点 | Sentinel 选主和旧主回归 |
| mysql | 暂停当前 MySQL 主库 | Orchestrator 提升、GTID 检查与尝试重新挂载旧主 |

建议先对照，再做 app，核对报告后逐个进行其余实验。不要整段批量执行。每次都先确认上次已经结束且拓扑稳定。

    ./lab experiment run baseline --profile steps --rps 4
    ./lab experiment run app --before 15 --hold 65 --after 30
    ./lab experiment run web
    ./lab experiment run db

下列两个实验可能改变持久化拓扑，存在数据丢失风险，仅适用于已备份的隔离实验。重做 MySQL 切换前至少等待 90 秒并检查恢复记录。

    ./lab experiment run redis --allow-promotion
    ./lab experiment run mysql --allow-promotion

--profile steady 为默认固定节奏，steps 每 5 秒将目标增加 1 RPS，从 1 增至 --rps 上限。目标 1 至 5 RPS，默认 2。每次最多一个在途请求，超时 3 秒，不追补积压请求，采样最长 20 分钟。实际速率可能更低。--before 为基线秒数 5～120，--after 为观察秒数 5～180。--hold 只适用于 baseline 和 app，5～120 秒。其他场景由真实选举、漂移、复核决定持续时间。

实验在基线最后连续成功三次后才能进入动作阶段。控制器记录 stop_requested、stop_completed、start_requested 和 start_completed；按场景额外记录 vip_moved、redis_promoted 或 mysql_promoted。这些是控制器观测时刻，精度受轮询间隔影响。action_complete 后等待三次连续成功，再记 stable 并进入观察。completed 表明流程和末尾检查通过，不保证整个实验无错误。

## 3. 读懂结果

    ./lab experiment list
    ./lab experiment report EXP-替换为上一步显示的完整编号

运行目录为 runs/EXP-UTC时间-随机后缀/。实验期间同步写请求和事件。正常结束自动生成其余报告。可在结束 120 秒后重跑 report，补查迟到的告警。报告命令不会触发停机。

| 文件 | 内容 |
|---|---|
| run.json | 运行参数、开始结束时间、状态、记录错误次数 |
| requests.jsonl | 每次请求的阶段、起止时间、延迟、HTTP 状态、业务成功标志、后端与两个 ID |
| events.jsonl | 动作、实例及 UTC 时间线 |
| alerts.jsonl | 接收窗口内的告警通知，保留 fingerprint、起止时间和关键标签。查询不可用且无缓存时不生成此文件 |
| summary.json | 总体和分阶段统计、目标实例、停止至确认恢复的时间 |
| phases.csv | 各阶段成功率、成功请求 p50/p95/p99，采用最邻近秩 |
| report.md | 可直接阅读的阶段对比和时间线 |

所有 *_ms 时间戳为 Unix 毫秒，elapsed_ms 为单调时钟测得的耗时。阶段按请求发起时刻划分。stop_to_verified_ms 包含计划停机、重新加入、健康检查等待，不等于用户实际中断时间或 MTTR。无成功请求的阶段分位数为空。建议通过请求明细判断首个失败与恢复成功的采样区间，并保留采样误差。若没有失败，请记录“本次采样未观察到失败”。

## 4. 交叉核对观测证据

- Grafana 实验看板 http://127.0.0.1:3000/d/experiments09 展示通知累计、采集状态、业务速率和事件日志。Loki 查询使用下方语句。Trace 查询参考 TRACING.md。
- 从 requests.jsonl 取一个非空 trace_id，在 Tempo 检索调用链，在 Loki 按 request_id 核对日志。连不上入口的请求可能没有 ID。
- Alertmanager 向 http://events:9188/alerts 发送 firing 与 resolved。Prometheus 默认每 10 秒采样，部分规则有 30 秒持续条件，短时故障可能无告警。事件库以接收时间关联实验开始至结束后 120 秒，可能包含无关或重复通知。用 fingerprint、startsAt、实例和事件时间人工核实。告警不自动作为根因标签。
- 本机 http://127.0.0.1:9188/events?after=0 返回最多 500 条记录，使用最后一条 id 作为 after 继续分页，可附加 from、to 毫秒时间戳。SQLite 位于 events 命名卷，独立于宿主机 runs 目录，两者均无自动清理策略。

    {service="events"} |= "替换为实验编号"
    {service="events"} | json | kind=~"firing|resolved"
    {environment="sre09"} |= "替换为一个请求ID"

## 5. 中断与恢复

同一项目目录内实验使用文件锁。不要在实验期间并行执行 ./lab failover、./lab down、修改路由或启动第二份工程。启用 CORE_IP 的跨主机模式只开放自动化基线实验。原来手动的 ./lab failover 保留，不自动创建报告。

Ctrl+C 和 SIGTERM 会尝试走恢复路径。断电、强制终止、Docker 服务失联或二次中断时仍可能留下停机实例。先运行 ./lab status 和 ./lab topology，对照 events.jsonl 检查已停止的具体实例。普通应用可用 ./lab compose ruoyi-backend start app1，再等待 ./lab verify 通过。数据库或缓存出现分歧时停止写入，按照 README 检查唯一主节点及 GTID，禁止清空复制历史。run.json 仍为 running 只能说明未正常收尾，不要直接重跑。先保存目录并核查状态。
