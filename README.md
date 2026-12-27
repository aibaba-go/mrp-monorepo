# MRP

面向泰国小型离散制造企业的多租户 MRP 系统：从客户询价、BOM、报价，到 MRP、采购、排程、生产、发货和反馈。

**当前状态**：设计与开发基座已建立，尚无产品代码。

| 目录 | 内容 |
|---|---|
| `AGENTS.md`、`AI-WORKFLOW.md` | 规则入口与协作流程，人和 AI 都先读这里 |
| `openspec/` | 需求正本 `specs/` 与变更过程 `changes/` |
| `docs/00-standards/` | 文档、编号、目录、后端、前端、界面标准 |
| `docs/30-design/` | 整体设计、评审、基座说明、ADR |
| `temp/` | 临时文件，不入库 |

代码目录 `apps/`、`packages/`、`services/`、`scripts/` 由第一个变更 `platform-skeleton` 建立，清单见 [Project-Baseline](docs/30-design/Project-Baseline.md)。

## 开发机准备

Git、Docker、Node ≥ 24、pnpm 12、[uv](https://docs.astral.sh/uv/)（自带管理 Python 3.12）、GitHub CLI、OpenSpec CLI ≥ 2.4，以及 Claude Code 的 SuperPowers 插件：

```text
/plugin install superpowers@claude-plugins-official
```
