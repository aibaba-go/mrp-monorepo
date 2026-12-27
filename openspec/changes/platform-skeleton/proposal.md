# platform-skeleton

所属版本：第 1 步（底座）。改动级别：L。

## Why

仓库目前只有规则和文档，没有代码。所有业务模块都需要同一套基础：能启动的后端与前端、统一的错误与配置方式、自动检查、部署和备份。先建好并验证它，后面的模块才能逐个交付。负责人还决定以后逐步增加服务器（ADR-003），因此从第一天就要检验多实例运行。

来源：`docs/30-design/Project-Baseline.md` §3～§5、`Overall-Design.md` §3 与 §8、ADR-003；行为以 SaiFlow 的 `platform-baseline` 规格为底本。

## What Changes

- 后端：按业务模块分目录的 FastAPI 工程；存活与就绪检查、统一错误、配置加载、模块依赖检查。
- 后台任务：可多实例运行的任务领取与回收机制，供以后的模块使用。
- 前端：web-pc 与 web-admin 两个空外壳，支持泰文、英文、中文，显示后端状态。
- 接口客户端由后端生成，并在 CI 中检查是否过期。
- CI、测试环境自动部署、生产手动部署、每日备份与恢复检查。
- 本地开发一条命令启动。

## Capabilities

### New Capabilities

- `platform-baseline`：平台基线，所有后续模块共用的基础行为。

### Modified Capabilities

无。

## 不做什么（Non-goals）

- 登录、成员、权限、公司隔离：见 `identity-and-members`、`tenant-isolation`。
- 审计、业务事件、编号、幂等、列表约定：见 `platform-services`。
- 正式的导航菜单、表格与表单组件：见 `web-shells`。
- WAL 持续归档：见 `wal-archiving`。在它完成前，备份最多丢失一天数据，因此**不得录入真实客户数据**。
- 监控看板、业务功能、车间端应用。

## Impact

- 新建 `apps/`、`packages/`、`services/api/`、`scripts/`、`.github/`、`docs/deployment/`。
- 从 SaiFlow 复制的文件按 Project-Baseline §3 处理；§4 列出的做法不带入。

## 已确认（负责人，2026-12-27）

- 同意 11 条需求；数据库备份存放到**阿里云 OSS**，不用 GCS。
- WAL 持续归档完成之前，不录入真实客户数据。
- 代码仓库为 GitHub 的 `aibaba-go/mrp-monorepo`。
- 没有测试服务器期间，测试环境运行在本机 Docker Desktop。

## Open Questions

| 问题 | 影响 |
|---|---|
| 测试服务器、域名、OSS 存储桶与密钥由负责人稍后提供 | 只影响部署部分，其余内容可以先做 |
