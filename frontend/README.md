# FinSight 课程前端

Vue 3、TypeScript、Pinia、Vite 与 ECharts。使用 [课程启动脚本](../scripts/start-course.ps1) 启动整个应用。在根目录运行 `npm ci --prefix frontend`、`npm --prefix frontend run build`。单独开发时先加载根目录的私有环境，运行 `npm --prefix frontend run dev -- --host 127.0.0.1 --port 5210 --strictPort`。

前端通过 Java 服务登录，接收 SSE 并读取有权限的原文与图表资源。浏览器仅使用公开的 `VITE_API_BASE_URL` 和 `VITE_API_PROXY_TARGET`。严禁将服务令牌或模型密钥写入 Vite 前缀变量。各页面与验证命令见 [操作说明](../docs/DEMO.md) 和 [部署说明](../docs/DEPLOYMENT.md)。
