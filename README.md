# 马哥教育 · SRE-AI-Lab v0.3

单机 Linux 教学版。覆盖 v0.1 业务、v0.2 监控日志、v0.3 负载均衡。双入口独立访问，同一个入口轮询两台 Java 后端。没有入口 VIP、MySQL 复制、Redis Sentinel、链路追踪或自动根因标注。MySQL 和 Redis 均为单点。

## 1 运行条件

建议专用的 x86_64 Linux 虚拟机，8 vCPU、16 GiB 内存、至少 40 GiB 可用空间。使用标准 rootful Docker Engine、Compose v2（建议 2.35.1）、Bash、Python 3.9+、curl、openssl、unzip。需要当前用户可以操作 Docker。首次构建需要 Docker Hub、gcr.io、Maven 仓库及 npm 网络访问。无需在宿主机安装 JDK 或 Node。包中有源码和 SQL，没有预拉镜像和依赖缓存。

仅用于隔离教学。cAdvisor 使用 privileged 和主机目录，Alloy 访问 Docker socket，挂载 ro 不能限制 Docker API 操作。仅在可信、无生产数据的实验机启动。保留回环绑定，勿暴露管理端口。使用模拟数据，勿录入真实个人信息。上游示例账号密码公开，首次登录后修改。

## 2 首次启动

在解压后的根目录运行，保持同一个用户。
    
    chmod +x lab
    ./lab check
    ./lab up
    ./lab status
    sleep 60
    ./lab verify

check 自动执行 init，首次生成 .env 和 mysql/03.sql，并逐项目解析配置。up 创建 sre03-web/db/cache/obs 四个独立桥接网络，缺少本地业务镜像时构建，等 MySQL、Redis 就绪后启动其他服务。首次启动可能较慢。若在构建阶段失败，可单独执行 ./lab build 查看失败步骤，再执行 ./lab up。修改源码后也要先 build，再 up。

|服务|本地 URL|说明|
|---|---|---|
|Web 1、2|http://127.0.0.1:8088 和 http://127.0.0.1:8089|初始 admin / admin123，保留图片验证码|
|Grafana|http://127.0.0.1:3000/d/sre03|admin，执行 grep '^GF_PASS=' .env 查看初始密码|
|Prometheus|http://127.0.0.1:9090/targets|11 个抓取目标|
|Alertmanager|http://127.0.0.1:9093|仅查看告警，没有外发通知|
|Loki|http://127.0.0.1:3100/ready|日志通过 Grafana Explore 查询|

若 Docker 运行于远程虚拟机，在个人电脑上使用 SSH 隧道，把 user@lab 换成实际地址。

    ssh -N -L 8088:127.0.0.1:8088 -L 8089:127.0.0.1:8089 -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 -L 9093:127.0.0.1:9093 user@lab

## 3 多实例实验

    for i in {1..6}; do
      curl -sS -D - -o /dev/null http://127.0.0.1:8088/prod-api/captchaImage | grep -i '^X-'
    done

观察 X-Web 固定、X-Backend 的地址轮换、X-Request-ID 随请求变化。改用 8089 对比。verify 检查两份前端、两入口各 8 次验证码请求的业务码和后端分布、Grafana 与 Alertmanager 健康、Prometheus 目标及核心指标、Loki 四个业务服务日志。它不替代登录、数据写入与文件上传人工验收。

1. 在 8088 登录，在系统管理中新建一个临时测试部门，多次刷新，确认不同后端读取一致。通过 8089 查询同一部门，测试完删除临时记录。两个端口在同一域下可能共享 Cookie。
2. 保持登录，执行 ./lab failover。该脚本短暂停止 app1，验证 web1 的 8 次 GET 请求，再用退出钩子启动 app1。测试期间刷新页面检查登录状态。若中断后实例未恢复，执行 ./lab compose ruoyi-backend start app1。等待启动后再次 verify。
3. 观察告警时可手工停止 app2 至少 60 秒，访问 Prometheus 的 Alerts 及 Alertmanager，看到 LabTargetDown 后恢复。

       ./lab compose ruoyi-backend stop app2
       ./lab compose ruoyi-backend start app2

4. 两个应用共用 Redis、Token 密钥和 ruoyi-backend/uploads。仅 app1 自动启动本地 Quartz，app1 停机时调度暂停。默认任务处于暂停状态，实验期间勿在线修改任务。此方案不提供分布式调度。Nginx 被动重试适用于部分请求，不保证在途写入无损。两个 Web 实例无自动入口切换。

## 4 查询与排障

PromQL 可直接粘贴到 Prometheus 查询框。

    up{job="springboot"}
    sum by(instance)(rate(nginx_http_requests_total[2m]))
    lab:http_rps:rate2m
    mysql_up
    redis_up

Grafana Explore 选 Loki。先从响应头取请求 ID，再在最后一条中替换 RID。入口使用 JSON 日志，Java 控制台以 rid= 关联。Alloy 只采集本实验 Compose 容器标准输出和错误输出，不含宿主机 journal、MySQL 慢日志文件或 Java 文件日志。

    {service=~"web1|web2"} | json
    {service=~"app1|app2"} |= "ERROR"
    {environment="sre03"} |= "RID"

常用命令如下。每个子项目复用根目录 .env，使用 lab compose 包装命令可避免找错环境文件。

    ./lab compose mysql logs --tail=80
    ./lab compose ruoyi-backend logs --tail=100 app1
    ./lab compose nginx exec web1 nginx -t
    ./lab compose prometheus exec prometheus promtool check config /etc/prometheus/prometheus.yml
    ./lab compose alloy logs --tail=80
    ./lab compose grafana restart
    ./lab down

- 数据库只在空目录首次运行 01 业务表、02 Quartz、03 监控账号 SQL。保留 .env、mysql/03.sql、mysql/data、redis/data 和上传目录，勿在已有数据时单独重建密码。若初始化中断先检查日志，确认备份后在全新目录重试。
- 502 先检查 app1/app2 的启动日志和数据库状态。若只有监控异常，查看 targets 的 last error。容器指标依赖宿主机 cgroup、Docker API 及数据目录，非标准环境需相应调整 host-monitoring。
- 日志延迟时查看 Alloy、Loki 日志和宿主机时间。Prometheus 保存 7 天，Loki 使用镜像内置本地配置，未设自动保留期限。关注磁盘空间。down 保留数据卷、绑定目录及外部网络。相同主机上请勿同时启动两份同名实验。
- 此版固定单机网络。若改变 WEB1、WEB2，保留 BIND=127.0.0.1 以便本机验收。依赖版本未全部锁定，首次安装需联网。

## 5 源码与验证边界

source/ 来自 https://github.com/yangzongzhuan/RuoYi-Vue/tree/v3.8.9 ，保留 source/LICENSE。修改包括 Actuator、Micrometer Prometheus、健康和指标路径授权、LabFilter、日志请求标识与日志级别。管理端点走容器 9091，不映射主机。前端在镜像构建阶段编译。部署脚本、监控配置及仪表盘在 source 外部。

交付前完成 Compose v2.35.1 配置解析、脚本语法、配置文件结构及 ZIP 完整性检查。构建机无 Docker daemon，尚未完成镜像构建、运行时配置加载或端到端验收。以上实验为目标验收步骤。
