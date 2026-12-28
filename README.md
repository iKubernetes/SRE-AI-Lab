# 马哥教育 · SRE-AI-Lab v0.5

单机 Linux 教学实验。13 个独立 Compose 项目，32 个长期服务。保留若依双前端入口、双 Java 后端及指标日志链路。引入 MySQL GTID 一主两从、ProxySQL 读写分离、Orchestrator 三节点 Raft、Redis 一主两从和三个 Sentinel。

**这是全新安装包。** 与 v0.3 使用不同的网络、项目名和数据目录，默认宿主机端口相同。请先在旧版目录执行旧版的 ./lab down，或使用另一台虚拟机。不要把旧版的数据目录、配置或 .env 复制到新版。此包不迁移旧数据。先用空白实验机和模拟数据。

## 1. 快速开始

建议 x86_64 Linux 专用虚拟机，16 vCPU、32 GiB RAM、100 GiB 可用磁盘，rootful Docker Engine、Compose v2.35+、Python 3.9+、unzip、curl。当前用户可执行 docker。首次构建需访问 Docker Hub、gcr.io、Maven 及 npm 仓库。包内含 RuoYi-Vue 源码、SQL 和 Orchestrator 源码归档，不含预构建镜像。无需安装 Java、Node 或 Go。

    unzip SRE-AI-Lab-v0.5.zip
    cd SRE-AI-Lab-v0.5
    chmod +x lab
    ./lab init
    ./lab check
    python3 test_offline.py
    ./lab build
    ./lab up
    ./lab topology
    sleep 60
    ./lab verify

init 生成本地随机凭据和运行配置。首次 up 自动创建 sre05-db/cache/web/obs 四个网络，缺少业务镜像时会自动构建。建议先 build 以分开排查联网问题。数据库网络预留 172.29.205.0/24，若与现有路由重叠，首次 up 前修改 .env 的 DB_NET 三段地址并再次 init。运行中不更换地址。Raft 固定使用 .21、.22、.23。

**验证边界**：打包环境无 Docker daemon，仅完成 Compose 配置解析、脚本语法、模拟角色与路由检查、压缩包完整性检查。镜像构建、服务运行、切换及业务验收均需在目标机验证。首次实验请按第 3 节逐项验收。不要在生产环境或含真实数据的主机使用。

## 2. 访问方式

| 服务 | 访问地址或内部端口 |
|---|---|
| Nginx + Vue | http://127.0.0.1:8088 和 http://127.0.0.1:8089 |
| Grafana | http://127.0.0.1:3000/d/sre05 ，admin 密码见 grep '^GF_PASS=' .env |
| Prometheus | http://127.0.0.1:9090/targets ，预期 15 个目标 |
| Alertmanager | http://127.0.0.1:9093 ，本地告警，无外发通知 |
| Loki | http://127.0.0.1:3100/ready ，使用 Grafana Explore 查询 |
| Orchestrator | http://127.0.0.1:13001 、13002、13003，优先查看 topology 中 Leader 对应的节点 |
| ProxySQL | 内部 proxysql:6033，管理端口 6032 |
| MySQL | mysql1、mysql2、mysql3 的 3306 |
| Redis / Sentinel | redis1～3 的 6379，sentinel1～3 的 26379 |

若依初始账号 admin，密码 admin123。首次登录及时修改。默认仅回环地址，远程实验可以在本地电脑运行以下命令，把 user@lab 换成实验机地址。

    ssh -N -L 8088:127.0.0.1:8088 -L 8089:127.0.0.1:8089 -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 -L 13001:127.0.0.1:13001 -L 13002:127.0.0.1:13002 -L 13003:127.0.0.1:13003 user@lab

## 3. 分步部署与验收

全量 up 已包含下列各步。也可在空环境先执行 init、check、build 后逐项操作。不要直接在单个项目中首次执行 docker compose up，集群初始化和验收由根目录 lab 负责。

    ./lab up mysql
    ./lab verify mysql
    ./lab up redis
    ./lab up sentinel
    ./lab verify redis
    ./lab up proxysql
    ./lab verify proxysql
    ./lab up orchestrator
    ./lab verify orchestrator
    ./lab up ruoyi-backend
    ./lab up nginx
    for p in loki alloy host-monitoring alertmanager prometheus grafana; do ./lab up "$p" || break; done
    sleep 60
    ./lab verify

| 命令 | 关键通过条件 |
|---|---|
| verify mysql | 一个可写主库，两副本连接正确、IO/SQL 线程正常，追平指定 GTID 快照，没有额外 GTID，业务表非空 |
| verify redis | 三个 Sentinel 返回同一主机名，CKQUORUM 成功，实际主节点连接两个副本 |
| verify proxysql | 运行时 10 组单写、20 组双读。检查普通读、锁定读、事务写入和回滚 |
| verify orchestrator | 三节点报告同一 Leader，三成员，三个 MySQL 都被发现且检查有效 |
| verify | 以上全部，另检查两端 Vue、每个入口的双后端分布、Grafana、Alertmanager、目标状态、关键指标及四个业务日志来源 |

脚本不会绕过图片验证码。请补做人工验收：从 8088 登录，在系统管理中新建测试部门，刷新多次并在 8089 核对结果，再删除临时记录。两应用共享 Token 密钥、Redis 和上传目录。只有 app1 开启 Quartz 自动启动，不提供调度器高可用。

## 4. 读写分离实验

单个 ProxySQL 对接两台 RuoYi 的主数据源，若依原生 slave 数据源保持关闭。10 为 Writer，20 为 Reader，使用 read_only 识别角色。副本延迟阈值配置为 10 秒。配置文件只用于首次引导，之后 ProxySQL 从数据目录的 SQLite 配置库加载。lab route 同步更新 runtime 和 disk，规则 1～4 由实验独占。

| 命令 | 行为 |
|---|---|
| ./lab route primary | 全部走主库，建立基线 |
| ./lab route safe | 默认仅将 lab_probe 的普通读取分流，真实若依业务仍走主库 |
| ./lab route notice | 在 safe 上增加 sys_notice 公告查询分流，适合业务演示 |
| ./lab route demo | 通用 SELECT 分流，排除部分锁定读。仅用于演示旧读风险 |
| ./lab stats | 查看查询摘要、命中组、累计次数 |

推荐先切换 notice，在若依“系统管理 → 通知公告”多次查询，然后运行 ./lab stats 查看 sys_notice 的实际命中组。新增、修改公告后立即查询，观察可能的复制延迟。事务持久性不能消除跨事务旧读。demo 可能导致刚更新的数据暂时不可见。演示结束执行 ./lab route safe。没有可用副本时读请求可能失败，不自动承诺回退。

## 5. 切换实验

一次只做一项，先等待全部正常。请用可丢弃的数据。下列命令会实际停止容器并改变拓扑。先保存快照。不要在同一时间重启 Docker、执行 down 或启动其他实验。

    ./lab topology
    ./lab failover app
    ./lab verify
    ./lab failover redis
    ./lab topology
    ./lab verify redis
    ./lab failover mysql
    ./lab topology
    ./lab verify mysql
    ./lab verify proxysql

- app 暂停 app1，连续访问 8 次验证码接口，再启动 app1。等待 JVM 就绪后再 verify。
- redis 停止当前主节点，等待 Sentinel 选出新主，启动旧节点并检查其回归，随后保存配置。每个 Sentinel 使用独立可写目录。请在已登录浏览器中验证切换后能否继续操作，记录中断时间。
- mysql 停止当前主库，等待 Orchestrator 提升副本，脚本本身不代替选主。旧主恢复后应为只读。仅在旧主没有复制通道且其 GTID 是新主子集时尝试重新挂载，随后核对代理路由。两次 MySQL 实验至少间隔 90 秒并确认恢复记录。故障期间请求可能失败，脚本不保证零丢失。
- 若切换失败，先检查 topology、各容器状态和 Orchestrator 恢复记录。脚本在 finally 中尝试重启旧实例，但断电或进程被强杀时不保证完成。若有额外 GTID、双写、双根或数据分歧，停止实验与业务写入，保留各节点数据，核对后从可信快照恢复。不要强行清空复制历史。
- 仅模拟单机容器停止，无跨主机故障隔离、网络分区 fencing 或 VIP。ProxySQL 只有一个实例。MySQL 和 Redis 均为异步复制，若旧主仍在接受写入，自动提升有双写风险。禁止用于生产。

## 6. 指标和日志

Prometheus 为三套 mysql exporter、三套 redis exporter、双 Nginx、双 JVM、Node、cAdvisor、Prometheus、Alertmanager、Loki 分别抓取指标。Grafana 预置数据源及概览看板。新增复制线程、延迟和 Redis 主节点数规则。指标名称与标签请在首次启动时核对。代理、Sentinel、Orchestrator 本版使用日志、管理接口和脚本核查，未提供专门的 Exporter。

    mysql_up
    mysql_slave_status_seconds_behind_master
    redis_up
    redis_instance_info
    up{job="springboot"}

Alloy 采集本项目容器标准输出与错误输出，不含额外文件日志。以下为 Grafana Explore 的 Loki 查询。

    {service=~"redis[123]|sentinel[123]"} |= "switch-master"
    {service=~"orc[123]|mysql[123]|proxysql"}
    {service=~"web[12]|app[12]"}
    {environment="sre05"} |= "替换为真实请求ID"

查看请求 ID 及实际处理节点。

    curl -sS -D - -o /dev/null http://127.0.0.1:8088/prod-api/captchaImage | grep -i '^X-'

## 7. 排障与数据保护

    ./lab status
    ./lab compose mysql logs --tail=100 mysql1
    ./lab compose orchestrator logs --tail=80 orc1
    ./lab compose proxysql logs --tail=80
    ./lab compose sentinel logs --tail=80 sentinel1
    ./lab compose ruoyi-backend logs --tail=100 app1
    ./lab compose prometheus exec prometheus promtool check config /etc/prometheus/prometheus.yml
    ./lab down

down 逆序停止，保留网络、数据、登录密钥与配置状态。再次使用 ./lab up 恢复，MySQL 已有数据目录启动时强制只读，脚本核对单根复制拓扑后开放主库。仅重启容器不会执行这一核对。若宿主机重启后没有写节点，先确认拓扑再执行 ./lab up mysql。请同时保留 .env、.state、各 data、uploads 和命名卷。首次初始化中断出现 .state/initializing 时先检查日志，勿删除标记盲目重跑。mysql/fresh.sql 仅供官方镜像在全新空数据目录初始化内部库后清除初始 GTID，严禁在已有实例手工执行。启动脚本不会自动覆盖非空业务库。

首次拉取失败检查 Docker Hub、gcr.io 及构建网络。cAdvisor 依赖标准 /var/lib/docker、cgroup 和 Docker API。仅在隔离可信环境运行，cAdvisor 使用 privileged，Alloy 可以访问 Docker socket，Sentinel 和 Orchestrator 的内部管理接口不要求认证。禁止发布这些内部端口。不要把初始化后的凭据、日志、数据目录或 Docker 配置输出上传到公开仓库。

## 8. 源码

- source/ 基于 https://github.com/yangzongzhuan/RuoYi-Vue/tree/v3.8.9 ，保留 MIT 许可证。沿用 v0.3 的 Actuator、Micrometer、请求 ID 过滤器和日志改动。
- orchestrator/upstream.tar.gz 为 https://github.com/percona/orchestrator/commit/63daf1c39d9634164fbaf634103dffe5bcd1ae6a 的源代码快照，含 vendor 和许可证。按其 go.mod 使用 Go 1.26.12 构建，开启 CGO，运行时每个节点使用独立 SQLite 和 Raft 目录。
- 根目录 lab 是 Python 3 脚本，test_offline.py 使用模拟数据测试分支，verify.py 是实际 HTTP 验收入口的一部分。请通过 ./lab verify 调用。
