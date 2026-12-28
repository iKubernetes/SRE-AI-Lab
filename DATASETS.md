# 马哥教育 · SRE-AI-Lab V0.9 数据集实验

## 1. 样本与目标

一条样本代表一次实验中的一个完整时间窗。训练目标是区分正常状态与被人为暂停的组件类型。标签为 normal、app、web、db、redis、mysql。其中 db 代表数据库代理，mysql 代表 MySQL 实例。故障转移成功时业务请求可能全部成功，这与某个实例正处于停机状态可以同时成立。本数据集用于窗口级分类，不能由此直接推出生产故障根因，也不训练大模型。

实验目录经清洗后与 Prometheus 时间序列、Loki 日志统计、Tempo 调用跨度和本地告警通知关联。输出包含复核快照和机器学习文件。使用 Python 3.9+ 标准库，不新增容器。所有命令在仓库根目录运行。

## 2. 无 Docker 体验

直接打开 examples/demo-review.html。示例为 6 次独立的合成应用实验，每次 60 秒，切分成 6 个 10 秒窗口。生成器刻意加入每次一条重复记录、一条无效记录和重复告警。可导入 examples/synthetic-decisions.json 查看规则演示，该文件由代码生成，未经过真人复核，不能作为真实标签。

    ./lab dataset demo
    ./lab dataset export demo examples/synthetic-decisions.json --name lesson
    unzip -l artifacts/lesson.zip
    python3 test_datasets.py

预期 36 个窗口，12 个状态边界窗口判为 unknown，24 个有效示例按 16、4、4 分配。examples/demo-export.zip 可直接查看。示例高度规则化，量小且仅含两个有效类别，不适合评估效果。重复使用命令时可另指定 --name demo2。已有快照、已导出的目录和 ZIP 不会被覆盖。

## 3. 采集真实实验

先完成 README 中的部署及验收。运行一组对照，再单独执行应用实验。其他场景及恢复要求参见 EXPERIMENTS.md。

    ./lab experiment run baseline --before 20 --hold 60 --after 20
    ./lab experiment run app --before 20 --hold 65 --after 30
    ./lab experiment list

待告警到达后，建议在实验结束 120 秒后刷新报告。以下 EXP-A、EXP-B 请替换为实际完整编号，不要使用路径。数据保留期内在原实验主机上执行。若只有旧版记录，可以把 V0.8 runs/EXP-* 目录复制到 V0.9 的 runs/ 目录并使用 --offline。

    ./lab experiment report EXP-A
    ./lab experiment report EXP-B
    ./lab dataset build EXP-A EXP-B --name batch01 --window 10 --traces 24
    ./lab dataset list
    ./lab dataset build EXP-A EXP-B --name local01 --window 5 --offline

仅接受环境 sre08、sre09 或 sre10、状态 completed、实验编号一致、时间不重叠的记录。未完成实验应先核查，不能仅修改状态字段。若请求全无效、无完整窗口或输入重复，构建将终止。--window 单位秒，可选 5、10、15、30、60。切换比窗口短时可能没有完整故障窗。必要时缩短窗口，仍不可把正常窗口强行标成故障。

| 来源 | 机制与限制 |
|---|---|
| requests.jsonl | 以请求完成时间分窗。拒绝编号错误、越界、时序反转、非有限或负延迟。按有效请求 ID 去重，缺失时按起止毫秒去重 |
| events.jsonl | 仅保留事件名和时间，作为候选标签依据。事件不是模型输入 |
| alerts.jsonl | 按通知到达时间计数，按指纹、状态、开始时间去重。只统计实验内通知，不使用实验结束后的到达数据 |
| Prometheus 9090 | /api/v1/query_range，步长 10 秒。按时间窗对各时点的汇总值取均值。速率使用既有 2 分钟记录规则，可能跨越实验开始时刻 |
| Loki 3100 | /loki/api/v1/query_range，按实验环境及业务组件筛选。去重后只留服务、时刻与错误标记。匹配 ERROR、异常、超时、5xx 等有限模式。达到 3000 条截断上限时整次实验的日志特征置空 |
| Tempo 3200 | 从请求中取唯一 Trace ID，按顺序等距抽样，默认每次实验最多 24 条，--traces 可设 0 到 100。按结束时刻统计标准组件的 Span 均值。采样均值不能当作全量延迟 |

所有网络采集只访问本机回环地址，不传出数据。请在 Tempo 24 小时保留期内采集。若监控组件不可用、数据过期或采集超限，优先检查 manifest.json 的 quality、issues、counts 和 recorder_errors。--offline 完全跳过三个在线 API。缺失值保留为 JSON null 或 CSV 空白。没有告警文件时告警计数为空；文件存在且窗口内没有匹配通知时计为 0。没有日志返回时日志计数未知。阈值告警与日志关键字只是证据，不能自动等同故障。

## 4. 人工复核

打开 artifacts/batch01/review.html。页面自包含，不依赖服务端。左侧按实验筛选，右侧对照窗口特征、UTC 事件和 Trace ID。按需从原始实验文件或 Tempo 查证。候选标签不会自动进入训练集。

- baseline 全部成功的窗口，或故障操作前、稳定后的全成功窗口，可建议 normal。
- 完整落在 stop_completed 至 start_requested 内的窗口，建议使用被暂停组件的类别。即使 VIP 已迁移，原节点仍处于暂停状态。
- 状态边界、信息不足或存在多个解释时保留 unknown。污染、误操作或不适用样本选择 exclude。两者都不会进入训练文件。无请求窗口和不足一个窗口的末尾已跳过。
- 点击标签后会记录判断。关闭前先点“下载复核结果”。下次可导入同一快照的 review.json 继续。导入将替换当前未保存判断，请先保存。

复核页可复制到其他电脑离线使用。复核文件含快照摘要和窗口 ID 到标签的映射，务必返回构建快照的主机执行导出。快照 ID 是 windows.jsonl 内容摘要，用于检测误配。页面含实验编号和少量 Trace ID，限内部教学使用。

## 5. 导出与使用

将下载的复核文件放在根目录或传入其路径。下列命令不会改写原始 runs 数据或快照。

    ./lab dataset export batch01 review.json --name train01

产物为 artifacts/train01/ 和 artifacts/train01.zip。

| 文件 | 用途 |
|---|---|
| train.jsonl、validation.jsonl、test.jsonl | 每行包含不透明 id、数值 features 和 label。训练只取 features |
| train.csv、validation.csv、test.csv | 扁平特征列与末列 label，可用于传统机器学习 |
| index.jsonl | 反查实验及起止毫秒。不可作为模型输入 |
| manifest.json | 版本、合成标记、样本与类别数、缺失统计、分组、警告、文件校验值 |

请求特征包括请求数、失败比例、成功请求 p95。状态特征包括可采集应用数、Nginx / MySQL / Redis 在线数、应用速率和最大复制延迟的窗口均值。附加日志条数、疑似错误日志数、告警通知与触发数，以及 Web、Java、MySQL、Redis 平均 Span 时长。时间为毫秒，lag_s 为秒。清洗后的 evidence 保留在快照目录内，训练 ZIP 不包含原始日志、SQL、请求头、故障时间线或 Trace ID。

仅导出已确认的六类标签。按已确认实验的时间先后分组，最后 max(1, floor(实验数 × 0.15)) 个实验用于测试，之前同样数量用于验证，其余用于训练。少于三次实验时全部进入训练集，验证和测试只有空文件。单个实验的窗口不会跨集合。正式评估需为各类故障重复采集多轮，轮换顺序并留足前后间隔，检查各集合类别分布。不得把样本编号、实验编号、场景、事件、阶段、时间戳、目标实例或标签加入特征。只在训练集拟合缺失值处理和标准化参数。不同快照独立划分，跨批次训练前需重新统一分组。

## 6. 验证边界

test_datasets.py 以本机临时 HTTP 服务模拟三个采集端，验证返回结构、清洗、日志正文剔除、候选边界、快照校验、分组及 ZIP。浏览器测试使用合成数据。完整 Docker 集群的真实故障数据尚需在实验机验收。
