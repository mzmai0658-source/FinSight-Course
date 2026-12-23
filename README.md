# FinSight Course v3.1.2 · 财报分析智能体

FinSight 用 DeepSeek Flash 和 LangGraph 拆解财报问题，用 SQL 和计算工具核对数值，再把结论连回财报原件的物理页。课程实验比较了直接问答、RAG、结构化工具和完整智能体。BERT 意图分类器、快速路由和多智能体保留为独立实验。

[下载 v3.1.2](https://github.com/mzmai0658-source/FinSight-Course/releases/tag/v3.1.2) · [数据和三套权重](https://github.com/mzmai0658-source/FinSight-Course/releases/tag/course-assets-v1) · [复现说明与实测记录](docs/REPRODUCTION.md) · [实验结果与局限](docs/COURSE-3.1.md)

## 选择运行方式

| 需要做什么 | 入口 | 需要自己的云端密钥吗 |
|---|---|---|
| 查阅 24 个批次、3,286 条已保存的脱敏记录 | 解压源码，双击 `00-打开查看.html` | 不需要，无需安装 |
| 在本地核对 180 个指标，重算检索和三套 BERT 预测 | `.\Start-FinSight.cmd -RestoreOnly` | 不需要，首次联网下载 |
| 启动资料库、公司页和实验中心 | 双击 `Start-FinSight.cmd` | 不需要，首次联网下载 |
| 问新问题、实时检索或新开云端实验 | 启动后按下文配置自己的账号 | 需要，服务可能计费 |

## Windows 一键部署

1. 使用 Windows x64，准备 Python 3.11 x64、Node.js 20 或更高版本、JDK 17 或更高版本、Maven 3.9、MySQL Server 8.4 或更高版本与 `redis-server.exe`。将 `py` 或 `python`、`node`、`npm`、`java`、`mvn` 和 `redis-server` 加入 PATH。MySQL 可使用标准安装目录，或设置 `FINSIGHT_MYSQLD` 指向 `mysqld.exe`。仅恢复数据和模型只需要 Python。无需 CUDA。建议预留 15 GB 可用磁盘空间。
2. 下载 [FinSight-Course-v3.1.2.zip](https://github.com/mzmai0658-source/FinSight-Course/releases/download/v3.1.2/FinSight-Course-v3.1.2.zip) 并解压至不含空格的短英文路径，或在 PowerShell 执行以下命令。使用新目录，保留自动生成的配置。**不要预先把 `.env.example` 复制成 `.env`。**
3. 在项目根目录双击 `Start-FinSight.cmd`，或用下面的命令启动。完成后在根目录生成的 `.env` 中查找 `ADMIN_USERNAME` 和 `ADMIN_PASSWORD`。每次新安装都会生成独立密码。

```powershell
git clone --branch v3.1.2 --depth 1 https://github.com/mzmai0658-source/FinSight-Course.git D:\FinSight
Set-Location D:\FinSight
py -3.11 scripts\verify_download.py
.\Start-FinSight.cmd
```

**关闭服务** 请先结束正在进行的问答和实验，再双击 `Stop-FinSight.cmd`。脚本检查进程归属后关停本目录的服务，保留本机数据。

启动后可打开 [登录页](http://127.0.0.1:25210/login)、[公司数据](http://127.0.0.1:25210/market)、[资料库](http://127.0.0.1:25210/reports)、[实验中心](http://127.0.0.1:25210/experiments) 或 [工作台](http://127.0.0.1:25210/workspace)。安装会创建本目录专用的 Python 环境、MySQL 数据目录、Chroma 索引及本机服务。首次需要从 GitHub、巨潮资讯和软件源下载资源，之后再次运行可复用已完成步骤。

## 启用真实问答

首次启动后，编辑本地 `.env` 中的 `LLM_API_KEY` 和 `DASHSCOPE_API_KEY`，分别使用自己的 DeepSeek 和阿里云百炼密钥。保留默认的 `deepseek-flash` 和 `text-embedding-v4`（1024 维）。确认当前没有进行中的任务后执行以下命令。

```powershell
.\Start-FinSight.cmd -RestartAgent
.\Start-FinSight.cmd -CheckOnly
```

在工作台询问「顺丰控股 2023 年全年合并营业收入是多少亿元？保留两位小数并给出来源。」可核对 **2,584.09 亿元** 与证据面板。仅查阅历史实验不会自动生成新答案。正常安装不重新 OCR、不训练模型，也不会开启整批付费问答。新问答会把问题及必要的上下文发送给所配置的模型服务。请勿公开 `.env`、`.runtime`、`.local_runtime`、会话和本地数据库。

## 数据版本

| 数据版本 | 公司 | 报告 | 事实 | 程序核验 | 未完整核验 | 派生 | 向量片段 |
|---|---:|---:|---:|---:|---:|---:|---:|
| course-base-v1 | 10 | 119 | 7,607 | 5,554 | 1,400 | 653 | 21,437 |
| course-expanded-v1 | 15 | 134 | 8,550 | 6,155 | 1,664 | 731 | 26,800 |
| course-expanded-v2 | 15 | 134 | 8,550 | 6,167 | 1,652 | 731 | 26,800 |

默认启用 `course-expanded-v2`。管理员可以切换版本。原 60 轮问答使用基础版，跨行业与图表复测使用扩容 v1，独立 60 题使用扩容 v2。**180 项程序核验**覆盖 15 家公司三年年报的营业收入、归母净利润、总资产和经营现金流。其他事实按表中状态分别保留。

## 公开资源能复现到哪一步

- [资源发布页](https://github.com/mzmai0658-source/FinSight-Course/releases/tag/course-assets-v1) 提供三版结构化事实和证据坐标、26,800 个去重的 1024 维向量，以及三个种子的中文 BERT 微调权重、分词器和配置。安装脚本自动下载并逐个检查 SHA-256。无需手工拼接 Chroma 文件或重新生成文档向量。
- [134 份披露清单](datasets/disclosures-134.json) 固定官方 PDF 地址、物理页数和 SHA-256。完整 PDF 从披露站点直取。公开包不包含全文 OCR、私有账户、原始会话或第三方云端模型权重。
- 数值证据使用 PDF 原件复查。叙述文本按同一物理页重新定位，扩容版的 26,800 个片段中有 176 个位置未提取到文字。原 OCR 的换行、表格和分段会影响在线检索。固定检索题另有离线重算脚本。云端模型响应、网络时延和未复核开放题无法保证逐字一致。
- [复现指南](docs/REPRODUCTION.md) 说明断点续传、离线验证和实测范围。[系统操作](docs/DEMO.md)、[首轮实验](docs/EXPERIMENTS.md)、[优化实验](docs/COURSE-3.1.md) 记录了研究设计与结果。历史记录保留一次解析异常。本轮 168 条回答、1,400 条分类标签和 30 道检索题仍需人工交叉复核。

项目原始源文件的许可见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。模型、财报、依赖与云端服务分别适用其来源条款，详见[第三方说明](docs/THIRD_PARTY.md)。
