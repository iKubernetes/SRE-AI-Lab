# 马哥教育 · SRE-AI-Lab v0.2

本版按早期课程规划从 V0.3 反向整理，基于 RuoYi-Vue v3.8.9。Git 快照创建于本次整理，非历史发布原件。版本说明及恢复命令见 HISTORY.md。

## 1. 目标与组件

浏览器从 Nginx 获取 Vue 静态资源。/prod-api/ 请求被转发给单个 Spring Boot 服务 app1，业务数据存入 MySQL，Redis 存储登录及缓存状态。MySQL 和 Redis 均为单实例，不含复制、VIP 和故障切换。

| Compose 项目 | 功能 |
|---|---|
| mysql | MySQL 8.0.41，自动建库并导入若依与 Quartz 表 |
| redis | Redis 7.4，AOF 持久化 |
| ruoyi-backend | 单个 Java 8 后端，挂载文件上传目录 |
| nginx | 单个 Web 入口，构建和托管 Vue，反向代理 API |
| prometheus | 9 个采集目标、告警规则及预计算规则 |
| alertmanager | 告警分组，默认不外发 |
| grafana | 自动装配数据源与概览看板 |
| loki | 容器日志查询 |
| alloy | 读取本项目容器日志 |
| host-monitoring | Node Exporter、cAdvisor |

业务项目额外包含 MySQL、Redis、Nginx 三个 Exporter。应用通过 Actuator 和 Micrometer 发布指标。cAdvisor 需要特权模式，Alloy 可访问 Docker socket。只在专用、可信、隔离的 Linux 实验机上使用。

## 2. 启动与业务验收

使用 x86_64 Linux、Docker Engine、Compose v2.35+、Bash、Python 3.9+、curl、openssl。首次构建需要联网访问镜像仓库、Maven 和 npm。建议 V0.2 使用 8 vCPU、16 GiB 内存、40 GiB 以上空闲磁盘。每个版本都要解压到独立目录。端口复用，切换版本前请在原目录执行 ./lab down，不复制 .env 或持久化目录。

    chmod +x lab
    ./lab check
    ./lab up
    ./lab status
    sleep 60
    ./lab verify

check 首次生成随机凭据和 MySQL 初始化脚本，up 自动创建外部网络、构建业务镜像并逐项启动。验证脚本检查 Vue 页面、验证码接口业务状态码、X-Web 和单一后端地址。可在宿主机复查响应头。

    curl -sS -D - -o /dev/null http://127.0.0.1:8088/prod-api/captchaImage

本机访问 http://127.0.0.1:8088 ，示例账号 admin，初始密码 admin123，首次登录后修改。使用图片验证码登录，在系统管理中新建测试部门，刷新后确认可见；执行 down、up 后复查持久化并删除测试记录。仅使用模拟数据，不向公网开放。远程虚拟机可使用 ssh -N -L 8088:127.0.0.1:8088 user@lab 访问。

## 3. 验证可观测性

| 本机入口 | 检查内容 |
|---|---|
| http://127.0.0.1:9090/targets | 9 个目标全部为 UP |
| http://127.0.0.1:9093 | Alertmanager |
| http://127.0.0.1:3000/d/sre02 | Grafana，admin 密码见 grep '^GF_PASS=' .env |
| http://127.0.0.1:3100/ready | Loki 就绪状态 |

verify 额外检查采集目标、核心指标和 web1、app1 日志。Grafana Explore 中分别使用 Prometheus 和 Loki 数据源查询。把 X-Request-ID 替换为实际请求的值。

    up
    mysql_up
    redis_up
    nginx_up
    jvm_memory_used_bytes

    {service="web1"} | json
    {service="app1"}
    {environment="sre02"} |= "替换为实际请求ID"

可选告警实验会中断本环境的业务。停止 app1 约 60 秒，在 Prometheus 核对 LabTargetDown，再启动并等待恢复。

    ./lab compose ruoyi-backend stop app1
    ./lab compose ruoyi-backend start app1


## 日志、停止与排障

    ./lab compose mysql logs --tail=80
    ./lab compose ruoyi-backend logs --tail=100 app1
    ./lab compose nginx exec web1 nginx -t
    ./lab down

初始化 SQL 只对空数据目录自动执行。保留 .env、mysql/data、redis/data 及 ruoyi-backend/uploads。不要在已有数据时单独重建凭据。修改源码后先 ./lab build 再 ./lab up。源代码许可证见 source/LICENSE。交付前做静态配置及模拟验收检查，未完成实际容器联调。
