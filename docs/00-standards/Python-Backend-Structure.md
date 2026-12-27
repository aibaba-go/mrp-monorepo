---
doc_id: STD-005
title: "后端结构"
type: standard
status: active
version: 1.0.0
updated: 2026-12-27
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
3. **租户**：由 `after_begin` 事件设置，业务代码不自行设置。每张业务表都有 `tenant_id`、行级安全策略和 `(tenant_id, id)` 主键。
4. **主键**：UUIDv7。
5. **数值**：`Decimal` + `ROUND_HALF_UP`；数据库用 `numeric`；JSON 用文本。
6. **时间**：存 UTC；“今天”和排程按公司或工厂时区计算。
7. **加锁**：锁键集中在 `core/locks.py` 登记，按 AGENTS §4 第 9 条的顺序获取，只用事务级锁。
8. **后台任务**：用 `FOR UPDATE SKIP LOCKED` 领取，带租约到期时间；重复执行结果相同。
9. **迁移**：每次变更新增迁移，不改已合并的。行级安全、触发器、授权手写。删除或改名的字段分两次发布：先停用，后删除。
10. **配置**：只读环境变量；缺少必需项时拒绝启动，报错只写变量名。
11. **错误**：抛 `AppError(status, code, message_key)`；界面文字由前端翻译。
12. **启动命令**：API 为 `uvicorn app.main:app`；后台进程为 `python -m app.cli <命令>`。

## 5. 检查

| 工具 | 范围 |
|---|---|
| `ruff check`、`ruff format --check` | 全部；行宽 100；规则 E、F、I、UP、B |
| `pyright` strict | `domain/` 与各模块 `service.py` |
| `tools/check_boundaries.py` | 模块依赖与内部文件引用 |
| `pytest`、`hypothesis` | 单元、集成（真实 PostgreSQL 18）、并发 |

集成测试只允许连接本机的 `mrp_test_*` 数据库。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0.0 | 2026-12-27 | 初版 |
