# 公开版复现指南

## 从空目录开始

先阅读 [README](../README.md) 的工具清单。Windows 安装器只在当前目录创建运行文件。请勿与旧安装、历史数据库或其他项目共用目录。准备一个短英文路径，例如 `D:\FinSight`。混用中文路径、空格或特殊字符可能导致 Redis、RabbitMQ 或批处理脚本启动失败。

```powershell
py -3.11 scripts\verify_download.py
.\Start-FinSight.cmd
```

第一条命令在没有 Git 的解压目录也能运行，会检查源码、脱敏实验结果和两份内部清单。核对外层 ZIP 时使用 `Get-FileHash .\FinSight-Course-v3.1.2.zip -Algorithm SHA256`，与同一发布页的 `SHA256SUMS.txt` 比较。安装器在单独进程里调用 PowerShell，不修改机器的执行策略。首次安装请保持窗口打开。中断后重新运行同一命令，已校验的文件可继续使用。

| 命令参数 | 行为 |
|---|---|
| `-RestoreOnly` | 创建虚拟环境，下载和验证数据，恢复 PDF 证据和索引，运行本地实验。无需 Java、MySQL、Redis 或 Node.js |
| `-SkipModels` | 省去三套 BERT 模型的下载与推理。再次执行默认命令可补齐 |
| `-LocalAssets D:\FinSightFiles` | 优先使用目录下原名的 Release ZIP 和名为 `<sha256>.pdf` 的原件。缺失文件仍联网下载 |
| `-PortOffset 1200` | 第一次安装时统一调整应用端口。当前目录后续复用该设置 |
| `-CheckOnly` | 检查已启动的网页、管理员登录、数据库、当前公司数、资料库和历史实验配对 |
| `-CheckOnly -CheckVersions` | 暂时切换三个已验收版本，完成后恢复。请在独立测试时执行，避免影响同一实例的其他用户 |
| `-RestartAgent` | 在修改本机云端密钥后重启本目录的 Python 服务。会中断当前请求，先结束问答 |
| `-CheckOnly -TestOnline` | 通过 Java/SSE 新建十个测试场景，调用所配置的云端模型，可能计费。仅在扩容 v2 且没有并发提问时运行 |

脚本为本机开发与课程验证设计。Windows 上实测的工具包括 Python 3.11、Node.js 24、JDK 23、Maven 3.9.12、MySQL Server 9.3、Redis、Chrome。Java 编译目标为 17。服务使用回环地址，开放到公网前需要另行部署和安全配置。本次没有验证 macOS、Linux 或容器的一键启动。

## 恢复过程和文件位置

| 阶段 | 文件与作用 |
|---|---|
| 来源检查 | [固定摘要](../scripts/reproduction-assets.json) 与 [原件清单](../datasets/disclosures-134.json)。下载的五个 ZIP 约 1.16 GiB，PDF 共约 519 MiB |
| 原件 | `data_root/financial_reports/submissions/` 内按 SHA-256 命名。读取前复查摘要、页数与表格选区 |
| 三版事实 | `data/runtime/submissions/ocr_trial/<version>/` 中的 `reports.json`、`facts.json`、`manifest.json` 和 `index.json` |
| 向量 | `.runtime/public/vectors/vectors.f32` 按小端 float32 存储 26,800 × 1024 个数值。`data/chroma_public` 为三套独立集合。重建后批量回读并检查 ID、来源、页码和向量值 |
| 本地模型 | `results/bert/<seed>/` 中的 safetensors、分词器、配置和训练记录。CPU 复测限制为最多四个线程 |
| 运行记录 | `.runtime/public/` 下的 `verified.json`、`retrieval-replay.json`、`bert-recheck.json`、`service-check.json` 与可选的 `pdf-check.json`、`sse-check.json` |
| 私有环境 | `.env` 和 `.runtime/public/installation.json` 包含本机生成的随机凭据。请一同保管，不要上传或共享。`.runtime/public/mysql` 是本次安装专用数据目录 |

完整部署在本地创建独立 MySQL 实例，使用应用用户和只读用户，初始化财务数据及 Java 业务表，最后导入已公开的实验记录。默认端口为 Vue 25210、Java 28290、Python 28129、MySQL 23317、Redis 26389、RabbitMQ 25688 和分布式通信 25689。若报端口冲突，使用不同目录加上 `-PortOffset`，无需停止现有数据库。

## 哪些可以独立重算

在已完成恢复的项目根目录使用下列命令。前面三项不依赖云端密钥。

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python scripts\public_audit.py
& $python scripts\replay_retrieval.py
& $python scripts\verify_public_bert.py
& $python scripts\public_verify.py --versions --pdfs
```

最后一项需要已启动服务，会登录本机 Java API，依次核对三个版本，恢复起始版本后，逐份比对该版的网页 PDF 和披露清单。默认扩容 v2 共 134 份。只需评估选定的 BERT 时可使用 `scripts\verify_public_bert.py --selected`。

### 原文与检索的复现边界

完整报告从[巨潮资讯](https://www.cninfo.com.cn/new/index)的原始披露地址获取。来源目录中没有用户账户、第三方云端权重和整份财报 OCR 正文。向量来自早期 OCR 文本，**向量相同不保证恢复的原文分段相同**。公开版按同一物理页和原分块相对位置投影 PDF 可提取文本，保留历史片段编号用于比对。基础版 172 个位置、两套扩容版各 176 个位置没有提取到文字，这些记录的 `text_available` 为假。复查结论以 PDF 实际内容为准。

如果本地有获授权的原始叙述文本，可在首次建库前把 JSON 数组放在 `.runtime/public/original-narratives.json`。每项按 `src/etl/submission_index.py` 的 `narrative_chunks` 输入提供 `stock_code`、`company`、`year`、`period`、`document_version`、`source_path`、`page` 和 `text`。会对原文分块重新计算标识并检查长度。请用独立目录做该项恢复。本次验证使用公开 PDF 路径，没有依赖这份可选文件。

冻结题的离线重算读取 [检索特征](../datasets/retrieval-features.json.gz)。每题保留问题摘要、重新编码的查询向量、查询词表及文档长度、词频和章节等特征。程序从这些输入和文档向量重算 BM25、向量精确 L2 排序、RRF 与改进排序，最后按题库里的原件、页码和片段编号判定。此功能仅覆盖冻结的 30 道题。在线页面对新问题会读取实际恢复的文本，并使用云端向量模型和 Chroma 近邻搜索，排名可能变化。

## 复测记录

使用从 GitHub 拉取的独立副本、单独的 Python 虚拟环境、MySQL 数据目录和 Chroma 集合。首个副本从 Release 实际下载五个资源包。另一个空目录通过一键入口复用这五个已下载的公开 ZIP，重新从披露站点获取 134 份 PDF，按端口偏移 1200 另建数据和服务。两次都使用本机已安装的开发工具，依赖下载可以使用包管理器缓存。

| 检查 | 观察结果 |
|---|---|
| 数值与原件 | 45 份年报的四项指标共 180 项通过原件及引用检查。通过登录后的 Java 文件接口逐份校验，134 份 PDF 的摘要和报告期全部匹配 |
| 三版覆盖 | 10 家 / 119 份 / 7,607 条事实 / 21,437 条向量。两套扩容各 15 家 / 134 份 / 8,550 条事实 / 26,800 条向量 |
| 离线检索 | 30 题 × 4 组，Recall@10 分别为 90.00%、6.67%、30.00%、96.67%，与保存的四组汇总相同。在线另测一道题，四组各返回 10 条 |
| BERT | 3407、42、2026 各运行 210 题，630 个预测类别与保存值相同。三个种子的准确率依次为 87.62%、95.24%、95.24%。预测一致与人工标注正确是两项不同的检验 |
| 实验记录 | 24 批、3,286 条脱敏记录。`qa-primary` 和 `qa-v31` 经统一评分后的 240 条同题对比可查 |
| 在线问答 | 查询、追问、计算、原表页码、缺失数据、原因分析、比较、绘图、澄清与取消符合脚本断言。原因题给出已核实数字与页码，明确证据不足，结果为部分完成。首次碰到限流后从第八题续测。改为滑动窗口等待后，第二个副本一次跑完十个场景 |
| 页面 | Chrome 覆盖 1920、1366、1280、768、390 像素宽度，58 次页面与图表检查，18 个 PNG / SVG 导出。检查空白、溢出和图表裁切 |
| 回归测试 | Python 1,739 项通过、11 项跳过、10 条警告。Java 142 项、前端 83 项通过。前端生产构建成功，保留大分包告警 |

这里记录的是安装验证、原件核对、离线重算与小规模云端抽测。[历史批次](COURSE-3.1.md) 保留原实验时间和评审状态，本次没有重新调用所有付费实验。历史完整诊断、候选原文、人工复核表和私有对话状态不公开。复跑新实验需使用新的批次编号。不要覆盖仓库中的历史记录。

## 常见问题

- **下载中断**　重新运行安装命令。部分下载保留为 `.partial`，支持续传时从断点继续。若官方链接失效，查看 `.runtime/public/missing.json`，把摘要匹配的原件放入 `-LocalAssets` 指定目录再执行。摘要不一致会停止安装。不要改清单来跳过校验。
- **模型未就绪**　未配置云端密钥时可浏览资料和历史结果，健康检查可能显示向量或模型不可用。需要新问题时按照 [README](../README.md) 配置，重启本目录的 Python 服务。未开通 OCR 不影响已有资料的核验。
- **服务状态**　查看 `.runtime/logs`、`.local_runtime` 以及 `.runtime/public/mysql/server.log`。请勿在正常运行的服务上手动重建 Chroma。需要重装时优先使用空目录。
- **在线测试遇到限流**　保留 `.runtime/public/sse-check.json`，等待服务限流窗口结束，再运行 `.\.venv\Scripts\python.exe scripts\course_smoke.py --resume`。只有首轮记录时，追问依赖原会话，应另开完整测试。请先检查云端余额和费用。
- **浏览器验证**　需本机 Chrome。按 [原开发环境的浏览器安装命令](DEPLOYMENT.md) 单独安装 Playwright 后执行 `.\.runtime\browser\Scripts\python.exe scripts\check_layout.py`。公开版截图与图表保存在本机 `.runtime`，不会覆盖历史图表。
