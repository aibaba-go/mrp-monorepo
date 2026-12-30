---
doc_id: STD-005
title: "后端结构"
type: standard
status: active
version: 1.7.0
updated: 2026-12-30
doc_source: manual
---

# 后端结构

适用于 `services/api/`。每层职责与 SaiFlow 的 STD-005 相同；**目录先按模块、再按层**，原因见 [Overall-Design](../30-design/Overall-Design.md) §3.2（决策 D3）。

## 1. 目录

```text
services/api/
├── pyproject.toml  uv.lock  .python-version  Dockerfile  .env.example  alembic.ini
├── alembic/versions/
├── app/
│   ├── main.py  config.py  cli.py  export_openapi.py
│   ├── core/            # 数据库与租户、权限、锁、编号、幂等、审计、事件、错误、日志、时钟
│   ├── domain/          # 纯函数：公式、规划、状态机
│   ├── modules/<module>/
│   │   └── router.py  schemas.py  service.py  repository.py  models.py  events.py
│   ├── integrations/    # 对象存储、邮件、PDF、SaiFlow
│   └── workers/
└── tests/               # unit/  integration/  concurrency/  golden/
```

## 2. 职责

| 层 | 做什么 | 不做什么 |
|---|---|---|
| `router` | 校验入参、检查权限、调用一个用例 | 写 SQL、开事务、调外部服务 |
| `schemas` | 请求与响应模型 | 引入 ORM、写业务规则 |
| `service` | 编排用例、加锁、控制事务 | 依赖 HTTP |
| `repository` | 本模块的全部 SQL | 写业务规则 |
| `domain` | 接收数据、返回决策 | 读时钟、数据库、网络 |
| `integrations` | 隔离外部服务 | 被 `router` 直接调用 |

## 3. 模块依赖

模块划分与依赖顺序见 [Overall-Design](../30-design/Overall-Design.md) §3.2，由 `tools/check_boundaries.py` 在 CI 检查。只能调用其他模块的 `service.py`；需要反方向时用事件。

## 4. 约定

1. **异步**：全部使用 `async`，SQLAlchemy 2 async + asyncpg。
2. **事务**：一个请求一个用例、一个事务，由 `service` 提交。外部调用（邮件、SaiFlow、对象存储）不放在持有锁的事务内。
3. **租户**：由 `after_begin` 事件设置，业务代码不自行设置。新建业务表按 §5。
4. **主键**：UUIDv7。
5. **数值**：`Decimal` + `ROUND_HALF_UP`；数据库用 `numeric`；JSON 用文本。
6. **时间**：存 UTC；“今天”和排程按公司或工厂时区计算。
7. **加锁**：锁键集中在 `core/locks.py` 登记，按 AGENTS §4 第 9 条的顺序获取，只用事务级锁。
8. **后台任务**：用 `FOR UPDATE SKIP LOCKED` 领取，带租约到期时间；重复执行结果相同。
9. **迁移**：每次变更新增迁移，不改已合并的。行级安全、触发器、授权手写。删除或改名的字段分两次发布：先停用，后删除。
10. **配置**：只读环境变量；缺少必需项时拒绝启动，报错只写变量名。
11. **错误**：抛 `AppError(status, code, message_key)`；界面文字由前端翻译。
12. **启动命令**：API 为 `uvicorn app.main:app`；后台进程为 `python -m app.cli <命令>`。

## 5. 新建业务表

1. 模型继承 `TenantMixin`（`core/tenant_tables.py`），得到 `tenant_id`、`id` 和主键 `(tenant_id, id)`。
2. 每个唯一约束、每个指向业务表的外键都包含 `tenant_id`，因为它们不受行级安全限制。
3. 迁移中建表后执行 `protect_table("<表名>")` 返回的语句。
4. 不属于公司的表写入 `tools/check_tables.py` 的例外清单，并说明原因。
5. 不用物化视图和 `SECURITY DEFINER` 函数；视图必须设 `security_invoker`。

**迁移中补数据**：迁移账号同样受行级安全限制，直接 `UPDATE` 会影响 0 行而不报错。先执行 `ALTER TABLE … NO FORCE ROW LEVEL SECURITY`，补完后恢复 `FORCE`，并检查更新的行数。

`tools/check_tables.py` 检查第 1～5 条；补数据要靠迁移的测试发现。

## 6. 新建接口

1. 每个接口用 `core/access.py` 中的一种方式写明谁能使用：`requires("<资源>", "<动作>")`、`requires_any(…)`（有其一即可）、`signed_in`、`someone` 或 `operator_only`。公开接口须加入 `tests/integration/test_access.py` 的清单。
2. 新资源在 `core/permissions.py` 登记，并在 `identity/service.py` 的预设角色中写明默认权限。**已有公司的预设角色要用迁移补上。**
3. `requires` 已进入请求中的公司，业务代码不再自己核对。平台运营人员进入公司后也经过它，权限与管理员相同，但 `membership_id` 与 `role_id` 为空。`signed_in` 只接受客户本人，用于账号类接口。
4. 新的拒绝原因在 `core/errors.py` 的 `MESSAGE_KEYS` 登记，未登记的不能使用。之后运行 `pnpm generate:api-client`，并在 `packages/ui/src/errors/messages.ts` 写英文说明；新资源的名称写在 web-pc 的 i18n 中。缺少任何一条时，前端检查不通过。

## 7. 保存数据与列表

| 需要 | 使用 |
|---|---|
| 操作日志 | 用例保存数据时调用一次 `record(db, 动作, 类型, 编号, 名称, 修改内容)`。忘记时提交会报错。新类型在 `core/permissions.py` 的 `RECORD_KINDS` 登记；金额与成本的值写 `None`，日志只显示“已修改” |
| 新建接口 | 加上 `submission` 依赖；事务开头调用 `earlier_result`，保存后调用 `remember` |
| 有编辑页的记录 | 模型继承 `VersionMixin`，接口加上 `based_on`，锁定该行后调用 `check_version` |
| 列表 | 接口参数用 `Listing`，加上自己的筛选参数，由 `read_page` 排序、搜索、分页 |
| 数量、金额 | 接口模型用 `core/fields.py` 的 `Quantity`：JSON 中为文本，不接受数字与超过 4 位的小数 |
| 可恢复的删除 | 表中加 `deleted_at`；列表默认不含已删除的；修改已删除的记录时返回 `record_deleted` |
| 重复与使用中 | 由数据库约束发现；用 `broken_constraint` 判断是哪一条，再用 `wrong`、`in_use` 说明原因。不先查后写 |
| PDF | 给客户与供应商的单据共用 `core/paper.py` 的版式，新种类加在 `_KINDS`；由 `integrations/pdf.py` 的 `document` 生成，接口用 `core/files.py` 的 `pdf_answer`。**所有文字用 `escape`**，图片与字体内嵌；发出时保存以后会变化的资料（名称、地址、负责人、单位）。样例：`crm/orders.py` 的 `document` |
| 单据编号 | 前缀写入 `core/numbers.py` 的 `PREFIXES`；**在保存数据的事务之前**调用 `take_number` |
| 通知其他模块 | 事务中调用 `EVENTS.publish`；接收方在 `workers/registry.py` 登记，用传入的 `db` 处理，重复送达不会再次执行 |

**新公司自带的数据**：由各模块提供函数，`main.py` 交给平台模块，在开通公司的事务中以 `mrp_auth` 执行。该账号对这些表只能新增，因此不能用会读回数据的 ORM 写法，见 `items/repository.py`。已有公司由迁移补上。

## 8. 检查

| 工具 | 范围 |
|---|---|
| `ruff check`、`ruff format --check` | 全部；行宽 100；规则 E、F、I、UP、B |
| `pyright` strict | `domain/` 与各模块 `service.py` |
| `tools/check_boundaries.py` | 模块依赖与内部文件引用 |
| `tools/check_tables.py` | 每张表的公司隔离，由 `pytest` 运行 |
| `pytest`、`hypothesis` | 单元、集成（真实 PostgreSQL 18）、并发 |

集成测试只允许连接本机的 `mrp_test_*` 数据库。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.7.0 | 2026-12-30 | §7 增加 PDF（FR-DOC-01、07、08） |
| 1.6.0 | 2026-12-29 | §7 增加数量、删除与恢复、重复与使用中；新公司的初始数据（FR-ITM-08、FR-COM-09） |
| 1.5.0 | 2026-12-29 | §6 说明运营人员进入公司时的权限（FR-ADM-08） |
| 1.4.0 | 2026-12-29 | 新增 §7 保存数据的约定（FR-IAM-14、FR-COM-01、11、FR-PLAT-21、22、FR-SET-04） |
| 1.3.0 | 2026-12-29 | §6 增加拒绝原因的登记与 `requires_any`（FR-COM-06、FR-IAM-20） |
| 1.2.0 | 2026-12-28 | 新增 §6 新建接口（FR-IAM-09） |
| 1.1.0 | 2026-12-28 | 新增 §5 新建业务表（FR-PLAT-18） |
| 1.0.0 | 2026-12-27 | 初版 |
