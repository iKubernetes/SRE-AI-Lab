# 马哥教育 · SRE-AI-Lab v1.0

默认单机实验，16 个 Compose 项目、41 个常驻服务和 1 个一次性卷初始化服务。两个 Nginx、两个 ProxySQL 分别配有独立的 Keepalived，两个 VIP 可独立漂移。保留若依双实例、Redis Sentinel、MySQL GTID、Orchestrator、Prometheus、Grafana、Loki 与 Alloy。可选三机入口详见 edge/README.md。

**请在空目录全新安装。** 不导入旧版 .env、.state 或数据库目录。若旧版本已运行，请先在其原目录执行旧版 ./lab down，避免宿主机端口冲突。新版独立使用 sre10 前缀，不迁移数据。不要同时运行两版。

### V1.0 · 训练、评估、推理与只读诊断

详细步骤见 [MODELS.md](MODELS.md)。仅需 Python 3.9+，无需 Docker、GPU 或第三方包即可从内置的合成数据训练一个 CPU 分类器。下面的步骤在解压目录执行。已存在同名模型时请改用 ./lab model serve demo 或使用新名称训练。

    chmod +x lab
    ./lab model demo
    ./lab model serve demo

浏览器打开 http://127.0.0.1:8090 。按 Ctrl+C 停止。合成样例仅有正常和应用实例两类，不代表真实故障诊断效果。完整环境额外支持 ./lab ops 读取当前观测证据，已训练真实模型后可选 ./lab ops --model real01 。该流程不执行自动修复。可选第 17 个 Compose 项目 model 不随默认 up 启动。

已在本机实际运行模型训练、评估、批量诊断、推理 HTTP 接口和浏览器交互。实时采样用隔离 HTTP 模拟端点测试，未在真实 Docker 集群做联调。

### V0.9 · 从实验记录到监督学习样本

数据处理使用宿主机 Python 标准库，无需 GPU 或新容器。可直接打开 examples/demo-review.html 体验复核，或查看 examples/demo-export.zip 中的合成样本。正式使用请阅读 [DATASETS.md](DATASETS.md)。V0.8 实验支持离线导入，只复制所需的 runs/EXP-* 目录即可。以下演示命令不启动 Docker。

    chmod +x lab
    ./lab dataset demo
    ./lab dataset list
    python3 test_datasets.py

打开 artifacts/demo/review.html，手动选择标签，下载 review.json 后放入项目根目录。运行以下命令生成 artifacts/my-demo.zip。

    ./lab dataset export demo review.json --name my-demo

### V0.8 自动化实验

详见 [EXPERIMENTS.md](EXPERIMENTS.md)。部署完成并通过 ./lab verify 后，先运行以下无故障对照。默认不执行停机。仅在隔离的教学虚拟机上使用。控制器由宿主机 Python 运行，事件服务通过 Compose 启动，使用 SQLite 持久化。运行结果保存在 runs/ 下。

    ./lab experiment run baseline
    ./lab experiment list

可选本地自测：python3 test_experiments.py 约 40 秒，使用临时 HTTP 业务入口与 SQLite，模拟 Docker 操作，不要求运行实验栈。已单独使用 Alertmanager 0.28.1 验证 firing 和 resolved 通知入库。没有在完整容器集群执行切换。

### V0.7 新增调用链实验

参见 [TRACING.md](TRACING.md)。若依 API 由 Nginx 创建 Trace，上下文传至 Java Agent，Collector 汇聚后发往 Tempo。Grafana 新增追踪看板 http://127.0.0.1:3000/d/trace10 。业务镜像构建需要 Maven Central 下载 Java Agent 2.14.0 并通过 SHA-256 校验。请使用全新的 .env 和网段，避免旧网络与新版冲突。

### 从交付包恢复 Git 历史

普通解压即可使用，不要求 Git。ZIP 根目录的 history.bundle 是独立 Git 历史。要查看历史，在解压目录运行以下命令。新克隆目录不包含原目录的临时凭据、运行数据及 bundle。

    git clone history.bundle ../sre10-git
    cd ../sre10-git
    git log --oneline --decorate
    git diff --stat v0.9 v1.0
    git worktree add --detach ../sre05-review v0.5

V0.5 的 ZIP 没有 .git。标签 v0.5 是用原包的 658 个文件新建的快照，原包 SHA-256 为 80a8dbcabfb8ec2b6859970a182f4d23285eeca85c73c91fdead3e96a3c76cc1。v0.6、v0.7、v0.8、v0.9 和 v1.0 依次在此基础上修订。未推送到任何远程。旧标签仅用于版本核对，请勿在运行目录切换标签。

### 双 VIP 的验证路径

| 入口 | 默认地址 | 流向 |
|---|---|---|
| 统一 Web | http://127.0.0.1:8080 | vip-client 转发至 172.29.215.250:80，再由持有 VIP 的 Nginx 分发 |
| 独立 Web | 8088 / 8089 | 分别直连 web1 / web2，用于对照 |
| Java JDBC | 172.29.214.250:6033 | px1 或 px2，管理端口不发布 |

每个 ha 容器拥有网络命名空间，其对应业务容器共享该空间。两组均以单播 VRRP 在 .31 和 .32 间选举，优先级 150 / 100，自动抢占。Web 探测首页，数据库探测经本地 ProxySQL 发往写组的只读状态查询。两组独立判定，数据库故障不强制 Web VIP 漂移。Web 首页正常不代表业务 API 正常。8080 是便于宿主机访问内部 VIP 的单点转发器。单机网络仅验证服务级切换。

首次完整启动和验收通过后，在无其他故障的环境逐条执行。切换脚本停止当前业务容器，保留其 Keepalived，确认备用节点持有 VIP 且有真实请求成功，再启动旧实例，等待抢占归位。预期从节点 1 漂移到节点 2 后回到节点 1。测试前确保两个优先节点正常。超时后查看日志，不要同时启动多个切换实验。

    ./lab topology
    ./lab verify ha
    ./lab failover web
    ./lab failover db
    ./lab verify proxysql
    ./lab compose nginx logs --tail=60 ha-web1 ha-web2
    ./lab compose proxysql logs --tail=60 ha-px1 ha-px2
    curl -sS -D - -o /dev/null http://127.0.0.1:8080/prod-api/captchaImage

切换期间已有 TCP 连接可能断开，客户端需要重连。规则同步由 ./lab route 依次写入，非事务化。一个代理异常时先恢复实例，再重放目标策略并验收。不要直接改某一台的配置库。Keepalived 需要 NET_ADMIN、NET_RAW 及 IP 协议 112。默认配置只在容器网络内操作地址。

## 1. 快速开始

建议 x86_64 Linux 专用虚拟机，16 vCPU、32 GiB RAM、100 GiB 可用磁盘，rootful Docker Engine、Compose v2.35+、Python 3.9+、unzip、curl。当前用户可执行 docker。首次构建需访问 Docker Hub、gcr.io、Maven 及 npm 仓库。包内含 RuoYi-Vue 源码、SQL 和 Orchestrator 源码归档，不含预构建镜像。无需安装 Java、Node 或 Go。

    unzip SRE-AI-Lab-v1.0.zip
    cd SRE-AI-Lab-v1.0
    chmod +x lab
    ./lab init
    ./lab check
    python3 test_offline.py
    ./lab build
    ./lab up
    ./lab topology
    sleep 60
    ./lab trace
    ./lab verify

init 生成本地随机凭据和运行配置。首次 up 自动创建 sre10-db/cache/web/obs 四个网络，缺少业务镜像时会自动构建。建议先 build 以分开排查联网问题。数据库网络预留 172.29.214.0/24，Web 网络预留 172.29.215.0/24，若与现有路由重叠，首次 up 前修改 .env 的 DB_NET 或 WEB_NET 三段地址并再次 init。运行中不更换地址。Raft 固定使用 .21、.22、.23。

**验证边界**：打包环境无 Docker daemon，完成 Compose 解析、脚本语法、离线测试、压缩包检查。使用独立的 Collector 0.123.0 与 Tempo 2.7.2 在本地发送并查询合成 Span，测试时修改了服务地址和存储路径。Java Agent 已在独立 JRE 21 加载，容器内 JRE 8 尚待验证。镜像构建、服务运行、切换及业务验收均需在目标机验证。首次实验请按第 3 节逐项验收。不要在生产环境或含真实数据的主机使用。

## 2. 访问方式

| 服务 | 访问地址或内部端口 |
|---|---|
| Nginx + Vue | http://127.0.0.1:8088 和 http://127.0.0.1:8089 |
| Tempo | http://127.0.0.1:3200/ready ，链路保留 24 小时（本地存储） |
| OTLP/HTTP | 本机 4318，仅用于发送测试 Span |
| 实验事件 | http://127.0.0.1:9188/health ，看板 http://127.0.0.1:3000/d/experiments10 |
| Grafana | http://127.0.0.1:3000/d/sre10 ，admin 密码见 grep '^GF_PASS=' .env |
| Prometheus | http://127.0.0.1:9090/targets ，预期 18 个目标 |
| Alertmanager | http://127.0.0.1:9093 ，告警发往本地 events |
| Loki | http://127.0.0.1:3100/ready ，使用 Grafana Explore 查询 |
| Orchestrator | http://127.0.0.1:13001 、13002、13003，优先查看 topology 中 Leader 对应的节点 |
| ProxySQL | 内部 px1、px2 的 6033，默认数据库 VIP 172.29.214.250:6033，管理端口 6032 |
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
    ./lab up tempo
    ./lab up otel-collector
    ./lab up ruoyi-backend
    ./lab up nginx
    # 等待 Java 和 VRRP 就绪后执行 ./lab verify ha
    for p in loki alloy host-monitoring events alertmanager prometheus grafana; do ./lab up "$p" || break; done
    sleep 60
    ./lab verify

| 命令 | 关键通过条件 |
|---|---|
| verify events | 确认本地实验事件服务及 SQLite 可访问 |
| verify trace | 经 Web VIP 触发只读探针，检查 Tempo 与 Loki 同一请求的证据 |
| verify mysql | 一个可写主库，两副本连接正确、IO/SQL 线程正常，追平指定 GTID 快照，没有额外 GTID，业务表非空 |
| verify redis | 三个 Sentinel 返回同一主机名，CKQUORUM 成功，实际主节点连接两个副本 |
| verify proxysql | 两个代理规则相同， 运行时 10 组单写、20 组双读。检查普通读、锁定读、事务写入和回滚 |
| verify orchestrator | 三节点报告同一 Leader，三成员，三个 MySQL 都被发现且检查有效 |
| verify | 以上全部，另检查两端 Vue、每个入口的双后端分布、Grafana、Alertmanager、目标状态、关键指标及四个业务日志来源 |

脚本不会绕过图片验证码。请补做人工验收：从 8088 登录，在系统管理中新建测试部门，刷新多次并在 8089 核对结果，再删除临时记录。两应用共享 Token 密钥、Redis 和上传目录。只有 app1 开启 Quartz 自动启动，不提供调度器高可用。

## 4. 读写分离实验

双 ProxySQL 经数据库 VIP 对接两台 RuoYi 的主数据源，若依原生 slave 数据源保持关闭。10 为 Writer，20 为 Reader，使用 read_only 识别角色。副本延迟阈值配置为 10 秒。配置文件只用于首次引导，之后 ProxySQL 从数据目录的 SQLite 配置库加载。lab route 同步更新 runtime 和 disk，规则 1～4 由实验独占。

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
- 仅模拟单机容器停止，无跨主机数据故障隔离或网络分区 fencing。两个 ProxySQL 共享路由策略，独立保存运行配置。MySQL 和 Redis 均为异步复制，若旧主仍在接受写入，自动提升有双写风险。禁止用于生产。

## 6. 指标和日志

Prometheus 为三套 mysql exporter、三套 redis exporter、双 Nginx、双 JVM、Node、cAdvisor、Prometheus、Alertmanager、Loki、Collector、Tempo 分别抓取指标。Grafana 预置数据源及概览看板。新增复制线程、延迟和 Redis 主节点数规则。指标名称与标签请在首次启动时核对。代理、Sentinel、Orchestrator 本版使用日志、管理接口和脚本核查，未提供专门的 Exporter。

    mysql_up
    mysql_slave_status_seconds_behind_master
    redis_up
    redis_instance_info
    up{job="springboot"}

Alloy 采集本项目容器标准输出与错误输出，不含额外文件日志。以下为 Grafana Explore 的 Loki 查询。

    {service=~"redis[123]|sentinel[123]"} |= "switch-master"
    {service=~"orc[123]|mysql[123]|proxysql"}
    {service=~"web[12]|app[12]"}
    {environment="sre10"} |= "替换为真实请求ID"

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
