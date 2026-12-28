# 马哥教育 · SRE-AI-Lab v0.1

本版按早期课程规划从 V0.3 反向整理，基于 RuoYi-Vue v3.8.9。Git 快照创建于本次整理，非历史发布原件。版本说明及恢复命令见 HISTORY.md。

## 1. 目标与组件

浏览器从 Nginx 获取 Vue 静态资源。/prod-api/ 请求被转发给单个 Spring Boot 服务 app1，业务数据存入 MySQL，Redis 存储登录及缓存状态。MySQL 和 Redis 均为单实例，不含复制、VIP 和故障切换。

| Compose 项目 | 功能 |
|---|---|
| mysql | MySQL 8.0.41，自动建库并导入若依与 Quartz 表 |
| redis | Redis 7.4，AOF 持久化 |
| ruoyi-backend | 单个 Java 8 后端，挂载文件上传目录 |
| nginx | 单个 Web 入口，构建和托管 Vue，反向代理 API |

本版只包含 4 个业务容器，无独立监控和日志平台。建议使用 4 vCPU、8 GiB 内存、40 GiB 可用磁盘的专用 Linux 虚拟机。

## 2. 启动与业务验收

使用 x86_64 Linux、Docker Engine、Compose v2.35+、Bash、Python 3.9+、curl、openssl。首次构建需要联网访问镜像仓库、Maven 和 npm。建议 V0.2 使用 8 vCPU、16 GiB 内存、40 GiB 以上空闲磁盘。每个版本都要解压到独立目录。端口复用，切换版本前请在原目录执行 ./lab down，不复制 .env 或持久化目录。

    chmod +x lab
    ./lab check
    ./lab up
    ./lab status
    ./lab verify

check 首次生成随机凭据和 MySQL 初始化脚本，up 自动创建外部网络、构建业务镜像并逐项启动。验证脚本检查 Vue 页面、验证码接口业务状态码、X-Web 和单一后端地址。可在宿主机复查响应头。

    curl -sS -D - -o /dev/null http://127.0.0.1:8088/prod-api/captchaImage

本机访问 http://127.0.0.1:8088 ，示例账号 admin，初始密码 admin123，首次登录后修改。使用图片验证码登录，在系统管理中新建测试部门，刷新后确认可见；执行 down、up 后复查持久化并删除测试记录。仅使用模拟数据，不向公网开放。远程虚拟机可使用 ssh -N -L 8088:127.0.0.1:8088 user@lab 访问。

## 日志、停止与排障

    ./lab compose mysql logs --tail=80
    ./lab compose ruoyi-backend logs --tail=100 app1
    ./lab compose nginx exec web1 nginx -t
    ./lab down

初始化 SQL 只对空数据目录自动执行。保留 .env、mysql/data、redis/data 及 ruoyi-backend/uploads。不要在已有数据时单独重建凭据。修改源码后先 ./lab build 再 ./lab up。源代码许可证见 source/LICENSE。交付前做静态配置及模拟验收检查，未完成实际容器联调。
