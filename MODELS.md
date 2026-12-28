# 马哥教育 · V1.0 模型训练与诊断实验

## 1. 五分钟离线演示

进入解压目录，Linux 或 macOS 的 Python 3.9+ 即可。已有 V0.9 导出目录或 ZIP 可以直接使用。无需复制旧版 .env 和数据库，也不需要先部署容器。Windows 可使用 WSL。

    chmod +x lab
    ./lab model demo
    ./lab model list
    ./lab model evaluate demo examples/demo-export.zip
    ./lab model predict demo models/demo/sample.json
    ./lab model serve demo

打开 http://127.0.0.1:8090 。页面展示训练、验证、测试三组统计，以及训练损失曲线、混淆矩阵、输入 JSON、各类别得分、特征贡献和排查建议。修改 app_up、error_ratio 或 p95_ms 后点“运行推理”，观察候选如何改变。用“恢复示例”重置输入。原始输入只作为请求体，不自动写回模型。终端按 Ctrl+C 停止。远程虚拟机可在客户端执行 ssh -N -L 8090:127.0.0.1:8090 user@lab。

另开终端验证接口。

    curl -fsS http://127.0.0.1:8090/health
    curl -fsS http://127.0.0.1:8090/model
    curl -fsS -H 'Content-Type: application/json' --data-binary @models/demo/sample.json http://127.0.0.1:8090/predict
    curl -fsS http://127.0.0.1:8090/metrics

若需对同一批合成实验逐窗生成报告，使用独立快照名。已有快照则复用，不必重复创建。

    ./lab dataset demo --name classroom
    ./lab model diagnose demo classroom --name demo-report

打开 reports/demo-report/report.md 和 diagnoses.jsonl。这里包含 36 个窗口，包括训练时排除的边界窗口。批量结果用于演示，不可将它们视为独立测试集的成绩。演示数据只有 6 个合成实验，训练 16 窗、验证 4 窗、测试 4 窗。样例的规则刻意简化，哪怕测试成绩满分，也不能证明真实环境中的泛化能力。

## 2. 使用真实实验数据

1. 依照 EXPERIMENTS.md 多轮收集对照与故障场景，轮换实验顺序，保留足够的独立实验。确保训练、验证和测试覆盖预期类别。尽量统一流量、时间窗和采集设置，避免分类器学到场景特有的采样方式。
2. 依照 DATASETS.md 构建快照，打开 review.html 逐条复核，下载 review.json。示例中的 batch01 指已经存在的快照名，train01 是新的导出名。
3. 训练前核对 manifest.json 中的 synthetic、groups、splits、warnings、缺失统计及类别支持数。真实数据须有正常和至少一种故障类别，才能解释正常与异常的差异。训练程序最低要求为两个不同标签。
4. 使用下列命令训练并复算原数据集评估。最后一条中的 batch02 建议采用独立的新实验，时间窗长度必须相同。

    ./lab dataset export batch01 review.json --name train01
    ./lab model train artifacts/train01.zip --name real01 --threshold 0.65
    ./lab model evaluate real01 artifacts/train01.zip
    ./lab model diagnose real01 batch02 --name incident02
    ./lab model serve real01 --port 8090

模型目录和报告目录禁止同名覆盖。再次训练请用不同名称。版本 1.0 沿用数据格式 0.9。只接受项目导出的 manifest、index 和三份 JSONL 所组成的完整目录或 ZIP，单个 CSV 不能提供实验分组校验。样本编号、实验编号、时间、候选标签、事件和 Trace ID 不进入模型。真实样本和合成样本的批量诊断不能混用。

## 3. 训练方法与指标

使用 Python 标准库实现带 L2 正则的多分类 Softmax 逻辑回归。模型适用于小规模、固定字段的窗口特征。没有内置神经网络训练、大模型微调或自动修复。

- 读取 17 个字段，校验摘要、样本编号、实验分组、数值与标签。缺失值必须明确填 null。requests 和 error_ratio 必填。时间窗秒数与模型保持一致。
- 仅在训练集计算中位数、均值和总体标准差。过滤全空或无变化的列，缺失值用中位数补齐，标准化后截断至正负 8。离线和在线共用同一处理函数。
- 零初始化，按类别频次倒数加权交叉熵，全批量梯度下降 200 轮，学习率 0.12，L2 系数 0.01，偏置不正则化。每 5 轮用验证集已见类别的平均交叉熵选择权重；若没有可用验证样本则采用最后一轮。测试集不参与选择。curve 中训练损失为相应更新前的加权交叉熵。
- 报告包含准确率、Macro F1、各类精确率和召回率、混淆矩阵及多数类基线。矩阵行为真实类别，列为预测类别。评估按最高分计算，拒判数另列。无验证或测试样本时显示空值。出现训练未见类别时必须检查 warnings 和每类支持数。
- 默认最高分低于 0.65 或有效列非空覆盖低于 50% 时返回 unknown。阈值是实验默认值，未做概率校准。候选依赖已训练标签，未训练的故障仍可能获得其他类别高分。相邻窗口高度相关，建议以独立实验为单位复核。
- evidence 给出第一名与第二名权重差乘以标准化特征值的前四项，按绝对值排序，未包含偏置和缺失列。特征贡献说明模型的分类依据，不足以证明因果关系。

## 4. 制品与服务

| 文件 | 用途 |
|---|---|
| models/名称/model.json | 数值参数、预处理、类别、阈值、窗口、来源及训练清单摘要 |
| evaluation.json | 训练曲线、指标、混淆矩阵和数据集警告 |
| report.md | 中文评估摘要 |
| predictions.jsonl | 逐条离线预测、真实标签和证据 |
| sample.json | 可直接 POST 的请求示例，真实环境可能含业务统计值 |
| checksums.json | 文件一致性检查，非来源认证 |

API 仅接受 features 和 window_seconds 两个顶层字段。缺字段、额外字段、时间窗不匹配或非有限数等会返回 HTTP 400。/metrics 暴露按 ok、unknown 和 rejected 分类的请求计数。默认宿主机模式仅监听回环地址；无认证，不要对外发布。

可选 Compose 服务须先有完整环境的 sre10-obs 网络和已训练模型。与宿主机模式二选一，默认端口均为 8090。以下命令在项目根目录执行，确保模型目录对容器 UID 65534 可读。API 使用只读挂载，不加载 pickle。

    MODEL_NAME=real01 docker compose -f model/compose.yaml up -d
    curl -fsS http://127.0.0.1:8090/health
    MODEL_NAME=real01 docker compose -f model/compose.yaml down

## 5. 只读运维辅助

    ./lab ops
    ./lab ops --model real01

第一条读取本机 Alertmanager 的活动告警、Prometheus 当前指标及 Loki 近五分钟错误匹配数。建议按告警 job 映射到人工排查项。缺失源在 missing 中列出，不等于零故障。只使用固定查询，不访问外部模型。

第二条要求真实实验训练的制品、已经初始化的 V1.0 单机栈和正常的本地探针。控制器以最多约 2 RPS 访问只读业务接口，采集一个与模型等长的新窗口，等待 3 秒后读取指标、日志、调用链和事件库，按数据集逻辑提取特征并在本地推理。它不依赖推理服务已经启动。查看 window.quality、window.features、window.trace_ids 和 window.prediction；顶层的告警与近五分钟日志属于额外证据，不用于替换模型输入。采集延迟可能导致信息不完整，必要时结合 Tempo、Grafana 和实验时间线人工核对。在线采样产生少量只读请求，不能替代无侵入式监控。

## 6. 验收

    python3 test_offline.py
    python3 test_datasets.py
    python3 test_model.py
    python3 test_live.py

test_model 实际执行 CPU 训练、复算、批量报告、HTTP 请求、错误输入和拒判测试。test_live 使用本机临时 HTTP 模拟端点和固定测试权重验证采样路径，不需要停止任何容器。真实集群联调、完整生产工作负载和恢复效果未验证。
