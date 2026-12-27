# MRP

面向泰国小型离散制造企业的多租户 MRP 系统：从客户询价、BOM、报价，到 MRP、采购、排程、生产、发货和反馈。

**当前状态**：平台骨架开发中（`openspec/changes/platform-skeleton/`），尚无业务功能。

| 目录 | 内容 |
|---|---|
| `AGENTS.md`、`AI-WORKFLOW.md` | 规则入口与协作流程，人和 AI 都先读这里 |
| `openspec/` | 需求正本 `specs/` 与变更过程 `changes/` |
| `docs/00-standards/` | 文档、编号、目录、后端、前端、界面标准 |
| `docs/30-design/` | 整体设计、评审、基座说明、ADR |
| `apps/`、`packages/` | 前端应用与共享库 |
| `services/api/` | 后端 |
| `scripts/` | 本地启动、部署、检查脚本 |
| `temp/` | 临时文件，不入库 |

## 开发机准备

Git、Docker、Node ≥ 24、pnpm 12、[uv](https://docs.astral.sh/uv/)（自带管理 Python 3.12）、GitHub CLI、Python 3（部署脚本使用）、OpenSpec CLI ≥ 2.4，以及 Claude Code 的 SuperPowers 插件：

```text
/plugin install superpowers@claude-plugins-official
```

Windows 可用 `winget install astral-sh.uv GitHub.cli` 安装 uv 与 GitHub CLI，装好后重新打开终端。

## 本地启动

先启动 Docker，再执行：

```bash
pnpm install
pnpm dev
```

`pnpm dev` 会启动数据库、执行迁移，并启动后端、一个后台进程和两个前端。显示 `[dev] ready` 后打开：

| 地址 | 内容 |
|---|---|
| http://127.0.0.1:5184 | 办公端 web-pc |
| http://127.0.0.1:5185 | 平台后台 web-admin |
| http://127.0.0.1:8020/api/v1/health/ready | 后端就绪检查 |

按 Ctrl+C 停止。数据库容器会继续运行，数据保留；删除它和全部本地数据：`docker compose -f scripts/dev/compose.yaml down -v`。

## 本机测试环境

`pnpm deploy:local` 把 `develop` 上已通过 CI 的最新版本部署到本机 Docker，之后一直运行：办公端 http://mrp.localhost:8090 ，平台后台 http://mrp-admin.localhost:8090 。说明见 [本机测试环境](docs/deployment/Local-Test-Environment.md)。

## 检查

```bash
pnpm lint && pnpm test && pnpm build     # 前端
pnpm generate:api-client                 # 后端接口改变后，重新生成客户端
node scripts/dev/test-api.mjs            # 后端：静态检查与全部测试（自动准备测试数据库）
pnpm --filter @mrp/e2e e2e               # 端到端，需先运行 pnpm dev
```

整套容器的检查（逐个替换、备份与恢复）在 CI 中运行，见 `scripts/tests/stack.sh`。

首次运行端到端测试前，执行 `pnpm --filter @mrp/e2e exec playwright install chromium`。
