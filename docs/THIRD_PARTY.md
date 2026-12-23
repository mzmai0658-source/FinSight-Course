# 开源及第三方资源使用清单

课程版保留原项目的开源许可和第三方归属。依赖以 requirements.lock.txt、前端锁文件、训练环境清单和 Java POM 为准。

## 模型与外部运行时

| 名称 | 使用版本 | 许可证 | 使用方式 | 关键义务与边界 |
| --- | --- | --- | --- | --- |
| DeepSeek 云端服务 | 配置模型 `deepseek-flash`。服务端版本由服务方维护 | 服务及账号条款需使用者核对。不在此声明托管权重许可证 | 统一承担规划、解释、审核、标题与其他生成任务，通过 httpx 调用 | 使用者准备私有 API 密钥并核对费用、服务和数据处理条款。不分发服务端权重，不报价。缺配置或失败不回退本地模型 |
| 百炼云端向量 | `text-embedding-v4`，1024维 | 云端服务及账号条款另行适用，不分发服务端权重 | 通过HTTP生成document/query向量，本地Chroma保存 | 同一索引固定模型、维度与算法指纹。私有密钥不进入持久化的向量函数配置 |
| [BAAI/bge-small-zh-v1.5](https://huggingface.co/BAAI/bge-small-zh-v1.5) | v1.5 | MIT | 旧索引兼容模式，新库不加载BGE权重 | 权重不入仓库。保留模型卡与MIT归属，不能作为云端失败回退 |
| [PaddleOCR / PaddleOCR-VL](https://github.com/PaddlePaddle/PaddleOCR) | `PaddleOCR-VL-1.6` | Apache-2.0。托管服务条款另行适用 | 历史数据处理使用该服务。公开部署读取原件和已冻结的向量，不会提交新 OCR 任务 | 凭据仅在私有配置。账号额度需按实际服务核对，不分发模型权重 |
| MySQL Server | 9.3.0（既有环境记录） | GPL-2.0 | 外部财务数据与业务数据库 | 用户自行安装。本项目通过标准网络协议访问 |
| Redis | 本机验收使用 5.0.14.1 | BSD-3-Clause | 外部缓存、配额、热点与 UV | 用户自行安装。不随仓库再分发 |
| RabbitMQ | 本机验收使用 4.3.6 | MPL-2.0 | 外部异步任务、发布确认与死信队列 | 用户自行安装。修改其 MPL 文件时需遵循文件级义务 |
| Prometheus | 用户本机安装版本 | Apache-2.0 | 可选指标采集 | Docker 镜像独立分发，保留上游声明 |
| Grafana | 用户本机安装版本 | AGPL-3.0 | 可选本地观测面板 | 仅作为外部服务使用。若修改并提供网络服务需核查 AGPL 义务 |

## Python主要依赖及相关运行包

| 组件 | 验证版本 | 许可证 | 本项目用途 |
| --- | ---: | --- | --- |
| LangGraph | 1.1.4 | MIT | v3 生产 Agent 状态图 |
| langgraph-checkpoint | 4.0.1 | MIT | LangGraph 运行依赖 |
| langchain-core | 1.2.23 | MIT | 消息及运行时协议 |
| pandas | 3.0.2 | BSD-3-Clause | 表格数据处理 |
| NumPy | 2.4.4 | BSD-3-Clause 等组合许可 | 数值计算 |
| openpyxl | 3.1.5 | MIT | Excel 读取 |
| SQLAlchemy | 2.0.48 | MIT | 数据库访问与模型 |
| PyMySQL | 1.1.2 | MIT | MySQL 驱动 |
| MySQL Connector/Python | 9.6.0 | GPL-2.0 with FOSS License Exception | 遗留导入链路驱动 |
| sqlglot | 30.17.0 | MIT | SQL AST 只读校验 |
| FastAPI | 0.136.0 | MIT | Python 内部 API |
| Uvicorn | 0.42.0 | BSD-3-Clause | ASGI 服务 |
| Pydantic | 2.12.5 | MIT | API 数据模型 |
| jsonschema | 4.26.0 | MIT | 对云端生成的 JSON 合同做独立客户端验证 |
| [httpx](https://github.com/encode/httpx/blob/0.28.1/LICENSE.md) | 0.28.1 | BSD-3-Clause | 统一云端生成传输、异步调用与取消传播 |
| Requests | 2.33.1 | Apache-2.0 | 既有 HTTP、数据导入与评测客户端 |
| sentence-transformers | 5.3.0 | Apache-2.0 | 显式历史BGE兼容模式。新云端索引不加载其权重 |
| DashScope SDK | 1.25.15 | Apache-2.0 | 保留的历史可选依赖。本轮百炼向量使用HTTP适配，不依赖SDK调用，不作为生成失败回退 |
| ChromaDB | 1.5.5 | Apache-2.0 | 本地向量存储 |
| Beautiful Soup | 4.14.3 | MIT | HTML 解析 |
| pypdf | 6.9.2 | BSD-3-Clause | PDF 文本处理 |
| pdfplumber | 0.11.9 | MIT | PDF 页面与表格辅助解析 |
| [pdfminer.six](https://github.com/pdfminer/pdfminer.six/blob/master/LICENSE) | 20251230 | MIT | pdfplumber的文本解析依赖。版本和许可取自已安装发行元数据 |
| pdf2image | 1.17.0 | MIT | PDF 页面渲染适配 |
| Pillow | 12.1.1 | MIT-CMU | 图像处理 |
| Matplotlib | 3.10.8 | Matplotlib License（PSF-compatible） | PNG 图表回退 |
| python-dotenv | 1.2.2 | BSD-3-Clause | 本地环境变量加载 |
| tqdm | 4.67.3 | MPL-2.0 / MIT | 批处理进度显示 |
| Loguru | 0.7.3 | MIT | Python 日志 |
| prometheus-client | 0.25.0 | Apache-2.0 / BSD-2-Clause | Python 指标 |
| pytest | 9.0.3 | MIT | 自动化测试 |
| [ReportLab](https://docs.reportlab.com/developerfaqs/) | 4.5.1 | BSD | 合成报告及技术报告 PDF |
| [PyMuPDF](https://pymupdf.io/licensing) | 1.27.2.3 | AGPL-3.0 或商业许可 | 生产OCR后处理、PDF原件取证、来源定位及验收。AGPL或商业双许可 |
| agentevals | 0.0.9 | MIT | 历史离线评测工具 |

Python 包均通过包管理器动态安装，未复制其源代码到本仓库。再分发二进制环境时，应一并保留各发行包自带的许可证与 NOTICE。

## Java 直接依赖与框架

| 组件 | 验证版本 | 许可证 | 本项目用途 |
| --- | ---: | --- | --- |
| Spring Boot / Spring Framework | 3.5.6 / 6.2.11 | Apache-2.0 | Web、Security、Validation、Redis、AMQP、Actuator |
| [Apache PDFBox](https://pdfbox.apache.org/3.0/getting-started.html) | 3.0.8 | Apache-2.0 | Java上传前解析原始PDF，检查损坏、加密和页面资格 |
| MyBatis-Plus | 3.5.12 | Apache-2.0 | 数据访问层 |
| MySQL Connector/J | 9.4.0 | GPL-2.0 with FOSS License Exception | Java MySQL 驱动 |
| Flyway Community | 11.7.2 | Apache-2.0 | 数据库迁移 |
| JJWT | 0.12.6 | Apache-2.0 | JWT 生成与校验 |
| springdoc-openapi | 2.8.9 | Apache-2.0 | OpenAPI / Swagger UI |
| Resilience4j | 2.3.0 | Apache-2.0 | 重试、熔断与限流 |
| Lombok | 1.18.40 | MIT | 编译期样板代码生成 |
| Micrometer / Prometheus registry | 1.15.4 | Apache-2.0 | Java 指标 |
| H2 Database | 2.3.232 | MPL-2.0 / EPL-1.0（发行POM列明） | 仅用于Java测试，不替代实际MySQL部署 |

Maven 传递依赖不在本表逐项展开，解析版本可由 `mvn dependency:list` 重现。构建产物若对外分发，应保留 JAR 内的 `META-INF/LICENSE*` 与 `META-INF/NOTICE*`。

## 前端直接依赖

| 组件 | 验证版本 | 许可证 | 本项目用途 |
| --- | ---: | --- | --- |
| Vue | 3.5.32 | MIT | 前端框架 |
| Vue Router | 4.6.4 | MIT | 路由 |
| Pinia | 2.3.1 | MIT | 状态管理 |
| Axios | 1.20.0 | MIT | HTTP客户端。记录锁文件实际解析版本，非package.json最低版本 |
| Apache ECharts | 6.1.0 | Apache-2.0 | 财务图表 |
| [vue-echarts](https://github.com/ecomfe/vue-echarts/blob/main/LICENSE) | 8.3.0 | MIT | Vue图表适配 |
| DOMPurify | 3.4.14 | Apache-2.0 OR MPL-2.0 | Markdown 生成后清理 HTML |
| Vitest | 3.2.7 | MIT | 前端行为测试 |
| jsdom | 26.1.0 | MIT | DOM 测试环境 |
| marked | 18.0.5 | MIT | Markdown 渲染 |
| TypeScript | 5.9.3 | Apache-2.0 | 类型系统与编译 |
| Vite | 6.4.3 | MIT | 构建工具 |
| `@vitejs/plugin-vue` | 5.2.4 | MIT | Vue 构建插件 |
| vue-tsc | 2.2.12 | MIT | Vue 类型检查 |
| `@types/node` | 24.12.2 | MIT | Node.js 类型声明 |

前端传递依赖与许可证可从 `frontend/package-lock.json` 和各包的 `node_modules/*/LICENSE*` 复核。


## 课程模型与数据

本地意图分类器基于 [Google 中文 BERT](https://huggingface.co/google-bert/bert-base-chinese) 微调。预训练权重按上游模型卡标注的 Apache-2.0 使用。训练使用 PyTorch、Transformers 与 scikit-learn。[三个微调检查点](https://github.com/mzmai0658-source/FinSight-Course/releases/tag/course-assets-v1) 单独分发，含分词器、模型配置、训练记录、改动说明与 Apache-2.0 许可。上游版本见 [Google BERT 固定快照](https://huggingface.co/google-bert/bert-base-chinese/tree/8f23c25b06e129b6c986331a13d8d025a92cf0ea)。

云端生成、文本嵌入和 OCR 的服务条款分别适用。真实公司资料的原件来自[巨潮资讯](https://www.cninfo.com.cn/new/index)等公开披露渠道。单份来源、物理页数和摘要见[披露清单](../datasets/disclosures-134.json)。安装器从原始站点下载报告。结构化财务事实、证据坐标、查询特征与数值向量单独提供，未再分发完整 PDF、OCR 全文或云端模型权重。使用者应按来源网站和所用服务的条款处理本地文件。合成样例只用于离线回归。

项目原始代码的 Apache-2.0 许可及 PyMuPDF 等依赖的说明见根目录 LICENSE 和 NOTICE。请同时保留上游相应通知及许可证。
