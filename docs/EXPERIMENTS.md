# 首轮实验规程与结果存档（v3.0）

本页保留第一轮的测量口径和命令。当前批次、重算、门槛、数据版本与结果见 [v3.1 复现说明](COURSE-3.1.md)。请勿用旧命令重写已归档的批次。

2026 年 12 月 14 日在独立课程库开始运行，12 月 15 日增加独立异常补测。时间戳按 UTC 保存，展示时可换算为北京时间。以下是首轮自动评分与待复核项，人工复核尚未完成。技术文档随实现更新，首次输出不覆盖。

## 固定条件

- 统一使用 DeepSeek Flash，temperature 为 0，max_tokens 为 3072，关闭思考模式。生成和向量请求均无静默模型替换。结构化工具使用财报事实和确定性计算，检索使用 text-embedding-v4 的 1024 维向量。主实验数据见 [基础版摘要](../datasets/base.json)，跨行业测试见 [扩容版摘要](../datasets/expanded.json)。
- `datasets/qa.json` 包含基础查询、比较、数值计算、追问、原文解释、缺失或错误前提各 10 轮。其中追问为五个两轮会话。每个问题保留独立预期行为和可用的数值、来源、期间及单位。测试样本与临时调试和人工异常分开。
- A 使用大模型，B 加入检索，C 使用 SQL 和计算，D 使用完整 Agent。A、B、C 分别携带本组已产生的会话文本，D 传递结构化状态。四组使用同一题库。主要实验从 Python 运行，Java/SSE 验证单独保存。
- 数值评分使用独立答案键，核对金额、单位和证据。对于需要解释的问题，程序仅提供暂定判断。`complete` 为空表示未完成最终判分。`provisional` 是程序暂定比例，`unsupported_proxy` 仅作筛查。空白指标不按零处理。异常、超时和中断保留在分母中。数据及代码摘要保存在每批 `manifest.json`，不同摘要禁止续写同一批。
- 一些批次的执行时间相互重叠，耗时会受当时网络及其他负载影响。第一轮 P95 可用于观察趋势。要作上线决定，应在相同负载、同题条件下顺序复测。云端服务版本可能更新，完全相同的参数无法保证返回相同文本。

## 问答与记忆

| 组别 | 自动通过 / 题数 | 暂定比例 | P95 | 待复核 |
|---|---:|---:|---:|---:|
| A 直接回答 | 10 / 60 | 16.67% | 2.125 s | 5 |
| B 检索增强 | 42 / 60 | 70.00% | 4.672 s | 5 |
| C SQL 与计算 | 53 / 60 | 88.33% | 5.375 s | 5 |
| D 完整智能体 | 59 / 60 | 98.33% | 5.484 s | 5 |

`qa-primary` 共 240 条，每组各 1 条错误记录。`memory-primary` 针对 10 组四轮对话运行 160 轮。M0 无记忆、M1 文本历史、M2 原有结构化状态、M3 改进状态的暂定逐轮通过率为 32.5%、35%、100%、95%。共 4 条运行异常，每组有 2 条待复核。M3 对长期偏好与单轮要求的处理在首轮之后又作了修正，有自动化回归测试。表中数值只反映首轮。当前默认保留 M2。

## 检索

`retrieval-course` 每家公司 3 题，共 30 道独立题。对同一公司和报告期间使用同一分块，返回前 10 条。BM25 使用财经术语、中文切分与词频，稠密检索按向量相似度排序，混合方法对两路排名累加 `1 / (60 + 名次)`。历史检索器保留。Recall@K 统计前 K 条覆盖相关块的比例，Hit@5 统计至少一次命中，MRR@10 使用首个相关排名的倒数，未命中记零。

| 检索 | Recall@5 | Recall@10 | MRR@10 |
|---|---:|---:|---:|
| BM25 | 86.67% | 90.00% | 0.6983 |
| Dense | 6.67% | 6.67% | 0.0444 |
| Hybrid | 20.00% | 30.00% | 0.1012 |

题目依据原文锚点和页码生成，仍需成员检查同义片段是否也应标为相关。程序诊断见 `results/diagnostics-vector.json`。抽查中同一段重编码相似度高，精确余弦与近似索引前 10 项重合，目标块仍可能排在较后位置。优先完善多相关块标注，再用独立题比较。不要根据这 30 题反向调参并报告原测试分数。

## 核验、扩容和错误分析

- `ablation-course` 从 10 道基础题派生 25 条人为错误与 5 条正确对照，分别重放于 V0 至 V3，共 120 条。离线规则逐层加入数值、请求、证据检查。错误拦截率依次为 0%、20%、60%、100%。V3 在这 5 条正确对照中没有误拦。该结果只描述构造样例上的规则覆盖。
- `ablation-independent` 为独立补测。取 35 份不同的半年报和三季报，均未作为主问答事实来源。30 条异常涵盖单位、年份、公司、页码、无依据原因、指标混淆各 5 条，另加 5 条正确对照。四组共 140 条，V0 至 V3 拦截数分别为 0、5、20、30，均未误拦正确对照。每条的具体理由见记录。此批只在本地运行，未增加模型调用。\n- `replay-course` 用 D 组有可用检查记录的 59 条回答重放四种检查组合，共 236 条。另有 1 条运行异常。重放的是已记录的核验状态，未留存完整核验前的原始生成草稿，耗时只表示重放开销。正常问答始终启用完整核验。
- `generalization-course` 新增公司各 5 题，共 25 题，原始文本评分通过 21 题。初版评分未完整识别图表中的数值。补充解析坐标轴、公司、金额与单位后，另跑 `chartcheck-course` 5 题并通过 5 题。两批结果分开，不能合并改写首轮数据。
- 实验中心可按题查看失败、证据与时间。`results/charts` 为已导出的 PNG 和 SVG，`results/smoke` 仅用于任务控制测试。

## BERT 与协作

[中文 BERT](https://huggingface.co/google-bert/bert-base-chinese) 的上游版本和摘要固定在 `training/fetch.py`。目标为七类主要意图。`datasets/intent-all.json` 中 50 条来自已有问题，1,350 条按模板和实体组合生成。每类 200 条，以同源表达族划分训练、验证、测试为 980、210、210 条。全部为待人工确认的候选标签。五家新公司不参与训练调参。

RTX 4060 Laptop 8 GB 上使用独立 CUDA 环境、PyTorch 2.7.1+cu128、AdamW、学习率 2e-5、长度 128、batch 8、梯度累积 2，最多 5 轮，按验证 Macro-F1 早停。三次微调约 29、28、21 秒，仅含训练程序记录的各轮任务时间。普通问答不会触发训练。每个种子的权重与指标分别保存在 `results/bert/<seed>`。

| 方案 | 验证 Macro-F1 | 同题测试准确率 | 同题测试 Macro-F1 |
|---|---:|---:|---:|
| BERT 42 | 96.62% | 95.24% | 95.10% |
| BERT 2026 | 97.60% | 95.24% | 95.10% |
| BERT 3407 | 100.00% | 87.62% | 87.40% |
| DeepSeek | — | 95.24% | 95.40% |

测试 Macro-F1 三次均值 92.53%，样本标准差 4.45 个百分点。依据验证集选中 3407，该模型在测试集得分低于另两次，说明当前验证结果对未知表达的代表性有限。`results/bert/comparison.json` 按同一 210 个题号和同一口径统计精确率、召回率、F1、混淆矩阵，未分类单列。`training.json` 包括各轮损失与预测。重训会产出新权重，请在单独的实验副本执行。

```powershell
py -3.11 -m venv .train
.\.train\Scripts\python.exe -m pip install -r training/requirements-cuda.txt
.\.train\Scripts\python.exe training/fetch.py
.\.train\Scripts\python.exe training/train.py
.\.venv\Scripts\python.exe -m experiments.compare_intent
```

最后一步需要 `intent-course` 的原始分类结果。已有冻结数据集时无需重建题库。重新标注后按新版本训练并比较，保留旧版模型与划分摘要。

- `route-course` 有 40 对样本。须满足置信度至少 0.90、类别验证精确率至少 95%、可确定性解析全部条件且无需历史或多意图处理。本批 0 道进入快速路径，全部回退。P95 变化 −0.84%，不能归为加速效果。
- `multi-course` 为另外 40 对复杂题。调度、财务、检索、综合、审核共享状态和证据编号，最多一次补充检索并沿用调用预算。暂定完成率变化 0 个百分点，P95 增加 30.46%，80 条解释待复核。
- 两项分别要求无新增错数及无依据结论。完成率增加至少 5 个百分点且 P95 增幅不超过 20%，或完成率不降且 P95 缩短至少 15%。当前均未达标。`results/gates.json` 保留原因，联合回归仅在两项独立通过后运行。

## 无密钥离线复现

只需已安装应用依赖的 Python 3.11 环境和源码目录。下列命令在新批次重放 35 条独立样例，完全不调用数据库、模型或 OCR。再次执行同一条命令可以续跑。预期 V0、V1、V2、V3 分别拦截 0、5、20、30 条异常，5 条对照均放行。耗时受本机负载影响。首轮离线批次沿用了统一实验清单的模型名称，调用数为零。后续清单明确写为 offline-rules。

```powershell
python -m experiments.run ablation --suite ablation-independent --id offline-demo
```

## 执行与重算

从根目录执行。新实验使用新的批次名。`--limit` 指定本次新增记录上限，去掉该参数继续同一批次。连续四条运行错误暂停。更改代码、题库、数据版本、模型参数或评分器后另起批次。在线批次会产生费用，建议逐批运行。`started.jsonl` 记录已发起请求，`records.jsonl` 保留首次结果，`calls.jsonl` 保存实际返回用量，`summary.json` 和 `metrics.csv` 用于汇总。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m experiments.run qa --id qa-repeat-01 --limit 8
& $py -m experiments.run qa --id qa-repeat-01
& $py -m experiments.run memory retrieval ablation --id repeat-01
& $py -m experiments.run intent route multi --id repeat-01
& $py -m experiments.run generalization chartcheck --id repeat-01
& $py -m experiments.run ablation --suite ablation-independent --id faults-repeat-01\n& $py -m experiments.ledger
& $py -m experiments.usage
```

`datasets/review/labels.csv` 有 1,400 条意图和 30 条检索标注，`datasets/review/answers.csv` 有 108 条回答。由两位不同成员分别填姓名、`pass` 或 `fail` 及复核依据。意见不一致或缺证据时保留待复核。命令 `python -m experiments.review qa-primary memory-primary multi-course generalization-course` 将重算结果写入 `results/rescored`，不覆盖首次回答。评审表仅用于内部记录，需使用私有的本地实验原始记录。

`results/usage.json` 首轮 10 批共 1,246 条记录。另有 140 条独立核验补测，合计 11 批、1,386 条，含离线消融、重放和补测。已记录 975 次生成请求，已返回的输入为 7,389,747 tokens，输出为 97,826 tokens。按 [DeepSeek 价格说明](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 和当时使用时段估算，缓存占比未知，对已记录生成量给出约 0.54–7.78 元的区间。早期检索缺少逐次向量用量。此估计不含 OCR、向量、交互测试和未返回的用量，实际费用以服务商账单为准。
