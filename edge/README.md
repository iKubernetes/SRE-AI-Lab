# 选配实验 · 两台独立入口主机与一台核心主机

三个 Linux VM，先完成单机验收，再扩展。两台入口机运行 host 网络的 HAProxy TCP 转发和独立的 Web、DB Keepalived。核心机仍运行原来的两个 Nginx、两个 ProxySQL 和全部业务数据服务。该方案可验证入口 VM 整机失效。核心机、其存储和底层网络仍是共同故障域。HAProxy 只做四层转发，SQL 路由由 ProxySQL 负责。

## 1 准备网络

示例核心机 192.168.50.10，入口 A / B 为 .11 / .12。提前核实 .100 与 .101 两个地址可独占，三台机器位于允许漂移的同一二层实验网，禁止连接公网。入口间允许 IP 协议 112，确保 VRID 71/72 不冲突，网卡名按 ip -br addr 调整。入口的 80、6033 必须空闲。仅允许两台入口访问核心机的 18081、18082、16031、16032，入口 6033 仅允许核心机访问。用隔离虚拟交换机或上游 ACL 限制 Docker 发布端口。host 网络与 NET_ADMIN 允许修改宿主机网卡，限专用实验 VM。

## 2 核心机发布后端

在已通过单机验收的核心机根目录，将下列一项写入 .env，每个键只出现一次。此时不设置 DB_ENDPOINT。

    CORE_IP=192.168.50.10

执行 ./lab check 和 ./lab up，再执行 ./lab verify。lab 自动合并 edge/nginx.yaml 与 edge/proxysql.yaml。前者增加两个 HTTP 端口，后者增加两个数据端口。管理端口不发布。若之前修改过配置，检查 ./lab compose nginx ps 与 ./lab compose proxysql ps 的实际绑定。

## 3 两个入口节点

分别解压同一 ZIP。在每台入口机项目根目录执行以下命令。

    docker build -t sre06-ha:local ha
    cd edge
    cp example.env .env
    chmod 600 .env

编辑 edge/.env。将 DB_PASS 替换为核心机根目录 .env 的同名值，不要复制其他凭据。A 使用 SELF=.11 的完整地址、PEER=.12、PRIORITY=150。B 互换 SELF / PEER，PRIORITY=100。核对两台 DEV、CORE_IP、WEB_VIP、DB_VIP。两个入口均执行以下命令。

    docker compose config -q
    docker compose run --rm --no-deps relay haproxy -c -f /usr/local/etc/haproxy/haproxy.cfg
    docker compose up -d
    docker compose logs --tail=60
    ip -br addr

正常时 A 独占两个地址。若双持立即停掉两侧入口项目，排查协议 112 及网络策略。核心机先用 curl -fsS http://192.168.50.100/index.html 验证入口。

## 4 切换业务连接

在核心机根目录 .env 增加两行，再执行 ./lab up ruoyi-backend，等待 Java 启动后执行 ./lab edge-check 和 ./lab verify。先启动入口，再更改 JDBC 连接地址，否则无法通过数据库连接验收。

    DB_ENDPOINT=192.168.50.101
    EDGE_WEB=192.168.50.100

通过 http://192.168.50.100 访问若依。外部流量走宿主机 VIP 与转发层，直接连接核心机发布的节点端口，绕过内部 VIP。./lab verify ha 仍检查内部地址归属与 8080，并使用当前 JDBC 入口核对写节点。外部双 VIP 的唯一持有者需在两台入口上用 ip -br addr 对照。不要同时运行内部与外部切换实验。

## 5 验收与回退

在 A 的 edge 目录执行 docker compose stop relay，等待约 15 秒，核对两个地址均在 B，核心机执行 ./lab edge-check，浏览器复查业务。A 执行 docker compose start relay 后观察抢占归位。也可以分别停止 ha-web 或 ha-db 检查独立漂移，随后 start 恢复。TCP 端口检查不能识别所有 SQL 逻辑错误。

回退时先移除核心机 .env 中 DB_ENDPOINT、EDGE_WEB，执行 ./lab up ruoyi-backend，待 ./lab verify 通过，再在两台入口的 edge 目录执行 docker compose down。最后移除核心机 CORE_IP，执行 ./lab up 并检查端口已收回。
