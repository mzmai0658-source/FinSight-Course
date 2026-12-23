# 部署与数据恢复

> **GitHub 公开版 v3.1.2** 请先读[公开版复现指南](REPRODUCTION.md)，从空目录运行根目录的 `Start-FinSight.cmd`，默认地址为 [127.0.0.1:25210](http://127.0.0.1:25210)。脚本会创建本机专用配置、数据库和索引。下文保留 v3.1 原开发环境的端口、私有快照及维护步骤，请勿混用。

## 已配置主机

在 PowerShell 中进入 `D:\FinSight-Course`。当前系统使用 Windows x64、Python 3.11、Node.js、Maven、JDK 23（项目目标 Java 17）和本机 MySQL。启动前确认 MySQL 正在运行。

```powershell
.\scripts\start-course.ps1
.\scripts\start-course.ps1 -CheckOnly
```

服务只绑定回环地址。应用运行日志在 `.runtime/logs`，RabbitMQ、Redis 配置和日志在 `.local_runtime`。脚本复用存活进程，检查到端口冲突时退出，不会停止其他进程。`-CheckOnly` 检查端口和 HTTP 响应，实际数据访问还需核对版本。工作台的问答、证据和文档访问均由 Java 鉴权。

| 组件 | 监听 | 独立存储或检查 |
|---|---|---|
| Vue / Vite | 5210 | [登录](http://127.0.0.1:5210/login) |
| Spring Boot | 18290 | [健康检查](http://127.0.0.1:18290/actuator/health) |
| Python / LangGraph | 8129 | [服务状态](http://127.0.0.1:8129/api/health) |
| MySQL | 3306 | 独立 schema `finsight_course_v1` |
| Redis、RabbitMQ | 6398、5678 | 单独目录、密码和 RabbitMQ 节点 |
| Chroma | 进程内 | `data/chroma_course`，模型 text-embedding-v4，1024 维 |
| SQLite、调用审计 | 进程内 | `data/runtime/course`，任务、资源、上传与用量分开 |

## 新机安装

将源代码放到独立目录。先准备 Python 3.11、MySQL、Java、Maven、Node.js、Redis 可执行文件。Redis 可以加入 PATH 或在私有配置指定 `REDIS_EXECUTABLE`。Erlang 与 RabbitMQ 使用固定包，准备脚本按摘要检查。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe scripts\prepare-native-packages.py
npm ci --prefix frontend
npm --prefix frontend run build
mvn -f backend-java/pom.xml package
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

按模板填写独立的服务密码、JWT 密钥、内部令牌和管理员凭据。为 JWT 与内部令牌分别生成至少 32 字节的随机值。`DB_*` 与 `MYSQL_*` 填同一业务账户，`SQL_DB_*` 为只读账户。三者指向同一课程库。云端生成与向量服务分别使用 `LLM_API_KEY` 和 `DASHSCOPE_API_KEY`。只有新增识别任务才需要 OCR 地址和令牌。不要把服务密钥写入 Vite 配置。若本机网络使用私有 CA，使用受信任的证书文件并保持 TLS 验证开启。

### 私有数据恢复

本机 `.runtime/course-input-v31` 为已校验的私有安装快照，含三版结构化记录、原件、识别产物与向量，另保留兼容所需的内部指针。不含登录账户和会话。`.runtime/full-input` 是初始基础版备份。仅在具备数据使用权限的环境迁移快照。公开源文件与汇总结果本身无法重建基础版原件。

1. 在新机复制私有快照至相同相对路径。确保目标数据库不存在、索引目录为空、两名服务用户专用于新安装。新建临时私有 `.env.install`，以 `.env` 为基础，仅将 `DB_USER` 和 `DB_PASSWORD` 换成有权新建数据库和授权的安装账号。保留独立的只读账号。安装环境不要用来运行问答。
2. 执行下列命令。恢复会先核对清单、摘要及维度，最后写入发布指针。恢复程序拒绝覆盖现有数据库。**已配置主机只运行 verify。**

```powershell
.\.venv\Scripts\python.exe scripts\restore_release.py verify --folder .runtime/course-input-v31
.\.venv\Scripts\python.exe scripts\restore_release.py restore --folder .runtime/course-input-v31 --env .env.install
```

3. 使用本机数据库管理工具创建 `fs_course_app@localhost`，密码与应用环境相同，只授予 `finsight_course_v1` 库内的业务与建表迁移权限。不要授予全局权限或转授权。启动课程服务，等待 Flyway 完成 Java 迁移。V11 增加实验任务、逐题记录、评分和模型表。安装时先由恢复脚本建立 `fs_course_reader`，再用以下命令补齐财报正文表的只读权限。完成后移出安装凭据，应用保持使用普通账户。

```powershell
.\scripts\start-course.ps1
.\.venv\Scripts\python.exe scripts\ensure_real_reader.py --env .env.install
.\.venv\Scripts\python.exe -m experiments.ledger
.\.venv\Scripts\python.exe -m scripts.course_versions
```

如迁移了首轮实验目录，`experiments.ledger` 会把允许展示的字段同步到实验库。`course_versions` 需要管理员登录，会依次切换三个数据版本并恢复原版本，安排在没有并发问答时运行。核对 `results/version-switch-v31.json`。如需另存快照，使用 `scripts/restore_release.py export --folder .runtime/new-snapshot --env .env`，目标目录必须是新路径。

### 新增年报的来源与核验

[巨潮资讯](https://www.cninfo.com.cn/new/index) 的 15 份披露原件在 [来源清单](../datasets/report-sources.json) 逐份列出链接、公告编号、披露时间、版本、SHA-256 与物理页数。选择恒瑞医药、顺丰控股、中国联通、金山办公、宝钢股份 2023–2025 年完整年报。原件确认后按内容摘要复用已完成 OCR。识别流程调用 PaddleOCR-VL-1.6，程序核对营业收入、归母净利润、总资产、经营现金流四项。60 个核心值已通过程序核对，涉及跨页与合计行的更正逻辑在 `scripts/course_cells.py`。其他事实仍保留各自的核验状态。

以下仅说明在独立基础版上重新扩容的顺序。已完成的安装无需执行。重新下载的文件必须重新核对哈希和修订情况。OCR 与向量构建可能计费。

```powershell
.\.venv\Scripts\python.exe scripts/collect_financial_sources.py --cohort datasets/expansion.json --manifest data/expansion.json --destination data_root/financial_reports/course
.\.venv\Scripts\python.exe scripts/course_ocr.py
.\.venv\Scripts\python.exe scripts/course_expand.py prepare
.\.venv\Scripts\python.exe scripts/course_expand.py index
.\.venv\Scripts\python.exe scripts/course_expand.py publish
```

原识别台账记录 3,794 页，15 份已完成。首次未收到作业号的三份材料经单独授权各重试一次，最多可能另计 740 页。遇到提交状态不确定时先核对服务商作业，不要重复提交。新增 5,363 条向量，分 537 次索引请求。发布后核对 134 份财报的覆盖情况、8,550 个事实、26,800 个文本片段。仅在核验通过后切换服务版本。

扩容 v1 的后续升级和复核方法见 [v3.1 说明](COURSE-3.1.md)。已有三版快照时直接恢复即可。扩容 v2 增加中国建筑三年共 12 个原件绑定，未新增 OCR 或索引向量请求。

## 接口与验证

| Java 接口 | 行为 |
|---|---|
| GET /api/experiments | 列表与进度 |
| POST /api/experiments | 管理员创建实验或继续批次 |
| GET /api/experiments/compare | 同题比较，参数为 left、right 及可选的 rescored |
| GET /api/experiments/{id} | 配置与详情 |
| GET /api/experiments/{id}/results | 逐题结果 |
| POST /api/experiments/{id}/cancel | 管理员取消 |
| GET /api/experiments/{id}/export | 下载允许展示的结果字段 |
| POST /api/retrieval/compare | 同题四种检索 |
| GET /api/models/status | 模型与分类器状态 |
| GET /api/datasets | 数据版本和覆盖范围 |
| POST /api/datasets/select | 管理员带上前一版本进行切换，避免并发覆盖 |

Python 入口使用内部令牌。模型诊断、原始提示词和私密设置不通过实验接口导出。CLI 实验写入本地目录，Web 任务还会同步任务状态。自动化测试需在根目录执行。浏览器检查使用单独安装了 Playwright、python-dotenv 的环境及本机 Chrome。`scripts/course_smoke.py` 会执行在线问答并创建测试会话。

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
mvn -f backend-java/pom.xml test
npm --prefix frontend run test
npm --prefix frontend run build
.\.venv\Scripts\python.exe scripts/check_release.py
py -3.11 -m venv .runtime/browser
.\.runtime\browser\Scripts\python.exe -m pip install -r scripts/requirements-browser.txt
.\.runtime\browser\Scripts\python.exe scripts/check_layout.py
```

源文件修改完成后用 `python scripts/course_manifest.py` 重新生成清单，`python scripts/course_manifest.py --check` 校验本地文件与清单是否一致。

## 本机文件与打包

在已配置目录生成分开的源码和结果包。脚本使用文件白名单和内容检查，结果会剔除原始对话状态、内部诊断及检索片段正文。题目、回答、证据编号、页码、排名与指标保留，重放摘要引用本机原始记录。已运行批次及内部复核文件留在本机。别把导出包覆盖到已有的原始记录目录。

```powershell
.\.venv\Scripts\python.exe scripts/course_manifest.py --zip
.\.venv\Scripts\python.exe scripts/course_results.py v31 v30
```

公开数据和三个种子的 BERT 权重通过 [GitHub Releases](https://github.com/mzmai0658-source/FinSight-Course/releases/tag/course-assets-v1) 单独分发。校验摘要见 `results/bert/weights.json`。原开发环境需要完整内部记录才能继续原批次。公开版可按[复现指南](REPRODUCTION.md)检查原件、复算检索和分类，并在新批次运行实验。
