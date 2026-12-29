---
doc_id: AGENTS
title: "MRP — AI 与工程师入口"
type: index
status: active
version: 1.0.0
updated: 2026-12-27
doc_source: manual
---

# MRP — AI 与工程师入口

**所有 AI 代理和工程师先读本文件。** 它说明产品是什么、按什么顺序读文档、哪些规则不能违反。

## 1. 产品

面向**泰国**小型离散制造企业（10～200 人）的多租户 MRP 系统。首版以 CRM、BOM、MRP 为核心，主线是：

询价 → 工程评估与 BOM → 报价 → 订单 → MRP → 采购与生产排程 → 发货 → 反馈 → 关闭

**不做**：核心财务（ADR-002）、线索与商机等营销功能。

## 2. 按需读取

| 要做什么 | 读什么 |
|---|---|
| 任何任务 | 本文件、`AI-WORKFLOW.md` |
| 了解整体方案、模块与版本 | `docs/30-design/Overall-Design.md` |
| 实现某项功能 | `openspec/specs/<capability>/spec.md` |
| 写后端 | `docs/00-standards/Python-Backend-Structure.md`（STD-005） |
| 写前端 | `docs/00-standards/React-Frontend-Structure.md`（STD-006）、`UI-Design-System.md`（STD-008） |
| 新建文档、编号或目录 | `docs/00-standards/` 下的 STD-001、STD-003、STD-004 |
| 涉及多实例、缓存、后台任务、迁移 | `docs/30-design/adr/ADR-003-scaling-path.md` |
| 从 SaiFlow 复制代码 | `docs/30-design/Project-Baseline.md` |
| 查原设计中尚未迁入的规则、页面、表 | 原型项目 `D:\aibaba\MRPEasy-ByCraftanything\app\docs`（只读） |

原设计与本仓库文档冲突时，以本仓库为准。

## 3. 仓库结构

```text
apps/          前端应用（pnpm）：web-pc、web-admin；V2 增加 shop-floor
packages/      前端共享库（pnpm）：api-client（生成）、ui、tsconfig
services/api/  后端 FastAPI，独立 Python 工具链
openspec/      需求正本与变更过程
docs/          长期文档
scripts/       部署、开发、测试脚本
temp/          临时文件，不入库
```

pnpm 只管理 `apps/*` 与 `packages/*`；`uv`、`pytest`、`ruff`、`alembic` 只在 `services/api/` 内运行。

## 4. 硬规则

**需求**

1. 不臆造需求。规格没有写明或互相矛盾时，记为 open question 并询问负责人。
2. 每处代码修改对应至少一个 `FR-*` 或 `NFR-*`；编码前先读它的 `AC-*`。
3. 一次变更只做一件事，不提前实现后续版本的功能。
4. 业务规则都有 `BR-*` 编号，代码注释引用编号；不在代码里自行发明规则。

**数据正确性**

5. 数量和金额用 `Decimal`，JSON 中用文本，禁止浮点数。
6. 状态只能由状态转换函数修改。库存流水、审计记录只增不改。
7. `domain/` 是纯函数：不读时钟、数据库、网络；`now` 作为参数传入。
8. 不为了让测试通过而修改黄金用例。
9. 改库存的用例按固定顺序加锁：排程锁 → 物料锁 → 单据 → 批次 → 预订。

**边界**

10. 租户在每次事务开始时设置，所有业务查询都受行级安全约束；应用不使用表所有者账号。
11. 不直接读写其他模块的表，只调用它的 `service`；列表需要显示或搜索对方的内容时，可以在查询中连接对方 `service` 公开的表，只读。
12. MRP 运算不改动库存与正式单据；外部单据须经人确认才生效。
13. 前端不实现业务公式，预览调用后端接口。

**可扩展到多台服务器**（ADR-003）

14. API 进程不保存状态：会话、限流、锁、任务进度都放在数据库，文件放在对象存储。
15. 后台任务可以多实例运行、可以重复执行；启动时不得假设自己是唯一实例。
16. 数据库迁移必须兼容上一版代码。

**安全与协作**

17. 密钥只在服务器环境变量与 GitHub Secrets 中；日志不写人名、邮箱、价格、密钥。
18. 新增依赖或违背已接受的 ADR，先写 ADR 并由负责人确认。
19. 不手改生成物：`.agents/skills/openspec*`、`.claude/skills/openspec*`、`packages/api-client/src/generated/`、`docs/30-design/openapi.json`。
20. 临时文件只放 `temp/`。

## 5. 编号与用词

- 编号：`FR` 功能需求、`NFR` 非功能需求、`AC` 验收标准、`BR` 业务规则、`SM` 状态机、`INV` 不变量、`GC` 黄金用例、`PG` 页面、`ADR` 架构决策。规则见 STD-003。
- 用词沿用原型的 `00-product/glossary.md`，迁入前以它为准：booking（不用 reservation）、item、lot、tenant（使用本系统的公司）。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0.0 | 2026-12-27 | 初版：以 SaiFlow AGENTS 3.5.0 为底本，合并原型项目的规则与 ADR-001～003 |
