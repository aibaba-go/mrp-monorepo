---
doc_id: WF-001
title: "AI 协作流程"
type: standard
status: active
version: 1.1.0
updated: 2026-12-29
doc_source: manual
---

# AI 协作流程

**OpenSpec 管做什么，SuperPowers 管怎么做，负责人确认每个决策点。** 本流程沿用 SaiFlow 的 WF-001 v2.1.0，差异见 §7。

## 1. 基本原则

1. 变更过程写在 `openspec/changes/<change>/`，长期成果写在 `docs/`。同一内容只写一次，其余用链接。
2. 一次变更一个目录，不另建全局过程目录（如 `docs/superpowers/`）。
3. 行为需求只有一份正本：`openspec/specs/<capability>/spec.md`。

## 2. 步骤

| 步骤 | 工具 | 产物 | 负责人确认 |
|---|---|---|---|
| ① 澄清 | `/openspec-explore` | 无，或变更内的笔记 | 边界与版本 |
| ② 规格 | `/openspec-propose` + `mrp-requirements` | `proposal.md`、`specs/<capability>/spec.md` | 逐条确认 SHALL 与 AC；`openspec validate <change> --strict` 通过 |
| ③ 方案 | `superpowers:writing-plans` | `plan.md` | 数据模型、接口、任务拆分；重要取舍另写 ADR |
| ④ 分支 | `superpowers:using-git-worktrees` | `feat/<change>` | |
| ⑤ 实现 | `superpowers:test-driven-development`、`superpowers:executing-plans` | 测试与代码 | 按 plan 的检查点 |
| ⑥ 验证 | `superpowers:verification-before-completion`、`superpowers:requesting-code-review` | `verification.md`：AC → 测试 → 结果 | 审阅结果 |
| ⑦ 收尾 | `/openspec-archive-change`，再 `superpowers:finishing-a-development-branch` | delta 并入 `openspec/specs/`，合并分支 | 确认合并；归档必做 |

**负责人 2026-12-28 授权**：不改变整体架构、也不与原型的功能设计冲突的变更，②③⑥⑦ 不必等待确认，由执行者按最优建议决定，完成后报告。以下仍须先确认：架构调整、与原型设计冲突、改动 SaiFlow 或共用服务器、难以撤销的操作、正式环境。

## 3. 改动分级

| 级别 | 标准 | 流程 |
|---|---|---|
| **S** | 不改变任何 SHALL 或 AC：样式、文案、重构、明显缺陷 | 直接改代码与测试，提交信息引用 FR/AC |
| **M** | 修改或新增少量 SHALL/AC，没有新实体、新接口 | ② → 简短 ③ → ⑤～⑦ |
| **L** | 新功能、新实体、新接口、架构调整 | ①～⑦ |

以下改动**至少按 M 处理**，因为出错后难以恢复：库存数量、批次成本、加锁顺序、租户隔离、已上线表的迁移。不涉及 SHALL 时可以没有 delta spec，但必须有 `plan.md` 和 `verification.md`。

不确定级别时按较高的一级处理。

## 4. 各类内容的正本

| 内容 | 正本 |
|---|---|
| 行为需求（FR + Gherkin AC） | `openspec/specs/<capability>/spec.md` |
| 业务规则与公式（`BR-*`） | `docs/20-requirements/business-rules/`；spec 只引用编号 |
| 规则的算例（`GC-*`） | `services/api/tests/golden/` |
| 非功能需求 | `docs/20-requirements/NFR.md` |
| 架构、状态机、ADR | `docs/30-design/` |
| 表和字段 | ORM 模型与 Alembic 迁移 |
| 接口 | 后端生成的 `docs/30-design/openapi.json` |
| 测试与部署证据 | 变更内的 `verification.md` |

原型文档按模块逐个迁入：做到哪个模块，就在它的变更里迁移对应的规则、需求和算例，保留原编号。业务规则没有算例的，先补算例再写代码。

## 5. 变更目录

```text
openspec/changes/<change>/
├── proposal.md                  # 为什么、范围、不做什么
├── specs/<capability>/spec.md   # delta spec
├── plan.md                      # 实施方案
└── verification.md              # 验证记录
```

- `plan.md` 引用 FR/AC，每个任务写明对应测试。涉及库存或排程时写明加锁顺序；涉及表结构时写明迁移如何兼容上一版代码。
- 不写 `design.md` 与 `tasks.md`，不用 `/openspec-apply-change`。`openspec status` 因此显示未完成，属于正常。
- 需求阶段不调用 `superpowers:brainstorming`。
- 纯文档或基础设施变更：`.openspec.yaml` 设 `skip_specs: true`，归档时加 `--skip-specs`。

## 6. 分支与发布

`feat/<change>` → `develop`（CI 通过后自动部署测试环境）→ `release`（手动部署生产）。提交信息以 `[<change>]` 开头，并写明 FR 编号。

## 7. 与 SaiFlow 的差异

| 差异 | 原因 |
|---|---|
| 命令为 `/openspec-*`，不是 `/opsx:*` | 本机的 OpenSpec 2.4.2 只生成 skill，不再生成 `/opsx:*` 命令 |
| 增加业务规则、算例的正本位置 | ERP 的公式多，出错代价高 |
| 库存、成本、租户、迁移改动至少为 M 级 | 同上 |

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.1.0 | 2026-12-29 | 记录负责人的授权：一般变更不必逐步确认 |
| 1.0.0 | 2026-12-27 | 初版 |
