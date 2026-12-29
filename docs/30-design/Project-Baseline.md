---
doc_id: DES-004
title: "开发基座"
type: design
status: active
version: 1.0.0
updated: 2026-12-27
doc_source: manual
related: [DES-001, ADR-001, ADR-003]
---

# 开发基座

说明写业务代码之前要备齐什么，以及从 `D:\aibaba\saiflow-monorepo`（检查时的提交为 `15a72cd`）复制什么、改写什么、不复制什么。第一个变更 `platform-skeleton` 按本文执行。

## 1. 状态

| 部分 | 状态 |
|---|---|
| AI 规则：`AGENTS.md`、`CLAUDE.md`、`AI-WORKFLOW.md`、`mrp-*` skill | ✅ 已建立 |
| OpenSpec：配置与 skill | ✅ 已建立；精简流程（只写 proposal、spec、plan）已在 2.4.2 上试走到归档 |
| 标准：文档、编号、目录、后端、前端、界面 | ✅ 已建立；界面规范为草稿，等品牌确定 |
| 技术栈与版本 | ✅ 见 §2 |
| 代码、CI、部署脚本 | ✅ 已完成 |

## 2. 技术栈与版本

起始版本与 SaiFlow 相同，之后由锁文件固定，两个项目各自升级。

| 部分 | 选用 |
|---|---|
| 后端 | Python 3.12、FastAPI ≥ 0.162、SQLAlchemy ≥ 2.1.6、asyncpg ≥ 0.32、Alembic ≥ 1.20、pydantic-settings ≥ 2.16、argon2-cffi、aiosmtplib、httpx、openpyxl |
| 后端工具 | uv 0.13.6、ruff ≥ 0.17、pytest ≥ 9.2 |
| 前端 | React 18.3、TypeScript 5.9、Vite 8、Ant Design 5.29、react-router 7、React Query 5、zustand 5、dayjs |
| 前端工具 | Node 24、pnpm 12、ESLint 10、Vitest 5、Testing Library、openapi-typescript |
| 运行 | PostgreSQL 18、Caddy 2、Docker Compose、GHCR、GitHub Actions |

**SaiFlow 没有、本项目新增**

| 依赖 | 用途 |
|---|---|
| WeasyPrint | 泰文单据 PDF（已验证，DES-003） |
| Pillow | 重新编码上传的图片（ADR-004） |
| hypothesis | 用随机操作检验库存不变量 |
| pyright | 弥补 Python 的类型弱点（ADR-001） |
| Playwright | 端到端测试 |

不带入的依赖：Stripe、PyMuPDF、sqlglot、psycopg、ECharts、react-grid-layout、前端的 SheetJS（Excel 由后端处理）。

## 3. 从 SaiFlow 复制什么

依据：统计每个文件的 import 依赖与项目名出现次数。

### 3.1 复制后改名即可

| 内容 | 文件 |
|---|---|
| 仓库配置 | `package.json`、`pnpm-workspace.yaml`、`eslint.config.js`、`.dockerignore`、`packages/tsconfig` |
| 后端基础（不依赖业务代码） | `clock`、`retry`、`locks`、`cookies`、`logging_setup`、`errors`、`schemas/common`、`schemas/health`、`health_service`、`integrations/storage`、`integrations/email`、`password_service` |
| 后端工程 | `Dockerfile`、`alembic.ini`、`alembic/env.py`、`export_openapi.py`、`tests/db_target_guard.py` |
| 前端基础 | `packages/api-client` 的客户端与生成脚本；`packages/ui` 的令牌、主题、字体、`decimal`；`services/api.ts`、`errors.ts`、`useSubmit`、`ConfirmButton`、`ErrorText`、`FieldError`、`i18n` 框架、测试工具 |
| 前端镜像 | `scripts/docker/` |
| 仓库检查脚本及其测试 | `check-no-secrets`、`check-generated-clean`、`require-ci-success`、`require-deploy-branch`、`is-branch-head`、`smoke-check` |

其中 `request_context` 引用了 LINE 诊断代码，复制时删去；`export_openapi` 去掉集成接口部分。

### 3.2 参考后改写

| 内容 | 为什么不能直接用 |
|---|---|
| 登录、会话、成员、角色 | 每个文件连带引用约 50 个 SaiFlow 文件，且含访客、LINE 登录、订阅额度。沿用会话令牌、验证码、口令的做法，代码重写 |
| 平台后台登录 | 做法沿用；与上面同样的耦合 |
| `config`、`main`、`dependencies`、`cli` | 只保留结构 |
| `db` | 增加租户设置（DES-001 §4.2）、多个数据库账号 |
| `compose.yaml`、`Caddyfile`、`db-roles.sql`、`env.example`、`local-env.sh` | 服务、账号、变量都不同 |
| `ci.yml`、`deploy.yml` | 保留五组检查与部署闸门；去掉 LINE、Archery；增加 pyright、模块边界检查、Playwright |
| `remote-deploy`、`backup`、`restore-check`、`vps-bootstrap` 及测试 | 见 §4 |
| `AppLayout`、`Page` | 菜单与文案写死 SaiFlow 页面 |
| 监控 `scripts/monitoring/` | 采集配置可用；看板与告警按 ERP 重做 |

### 3.3 不复制

- OCR、模板、复核、报表设计器、数据同步、集成接口服务端、套餐与支付、LINE 相关代码。
- `.claude/skills/openspec-*` 与 `.claude/commands/opsx/`：由旧版 OpenSpec 生成；本仓库已用 2.4.2 重新生成。
- `.claude/archive/`、`legacy/`、SaiFlow 的产品文档与需求。
- `docs/01-templates/`：EPIC、验收标准等模板在 SaiFlow 自己的新流程中也不再使用。

## 4. 不能照抄的做法

这些做法在 SaiFlow 可以工作，但不适合 ERP 的写入量，或不允许多台服务器：

| SaiFlow 的做法 | 问题 | 本项目 |
|---|---|---|
| 审计日志每写一条都取**全局锁**，直到事务结束（`audit_repo.lock_chain`） | 所有公司的写操作排成一队；还会与库存锁互相等待 | 业务事务只新增记录；由后台任务按公司分批计算校验链 |
| 限流计数放在进程内存（`rate_limit.py`） | 每多一个进程，限额就放大一倍；重启后清零 | 计数存数据库，参考其 `integration/quota.py` |
| OCR worker 启动时，把所有“处理中”的任务视为遗留任务（`ocr/worker.py` 的 `startup=True`） | 第二个 worker 启动会打断第一个正在做的任务 | 任务带租约，只回收租约过期的 |
| 部署脚本在同一台机器上迁移、重启全部服务 | 只适用单机 | 迁移、更新 API、更新 worker 分成独立步骤 |
| 每日 `pg_dump` | 最多丢一天数据 | 增加 WAL 持续归档 |
| 依赖中提交事务以延长会话（`get_optional_principal`） | 只设置一次的租户变量会失效 | 租户在每次事务开始时设置（已验证） |

可以借鉴的：提醒任务用唯一键防止重复发送（`reminder_service`）；多实例接口服务把限流和并发数放在数据库（`integration/`）；测试数据库的安全检查。

## 5. `platform-skeleton` 的内容

1. 初始化 git，建立 `develop`、`release` 分支与 GitHub 仓库。
2. 按 §3.1 复制并改名，按 §3.2 改写配置、Compose、CI、部署脚本。
3. 建立 `core/`、`domain/`、`modules/` 目录与依赖检查；提供存活与就绪检查。
4. 建立 web-pc 与 web-admin 的空外壳，三种语言可切换。
5. 本地一条命令启动；测试环境自动部署。

**通过条件**：CI 全部通过；同时运行两个 API 容器和两个 worker 的测试通过；备份能恢复；仓库中不再出现 `saiflow` 字样（与 SaiFlow 对接的代码和说明文档除外）。

**开工前需要**

| 事项 | 谁 |
|---|---|
| GitHub 仓库、测试服务器、域名、阿里云 OSS 存储桶 | 负责人 |
| 本机安装 uv、GitHub CLI，并为本项目启用 SuperPowers（检查时均缺） | 开发者 |

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0.0 | 2026-12-27 | 初版 |
