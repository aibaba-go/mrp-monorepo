# platform-skeleton 实施方案

规格：[`specs/platform-baseline/spec.md`](./specs/platform-baseline/spec.md)（负责人 2026-12-27 同意，备份改用阿里云 OSS）。
目标：得到一套能启动、能检查、能部署、能同时运行多个实例的空系统，供后续模块使用。

## 1. 设计决定（负责人 2026-12-27 同意）

| # | 设计 | 理由 |
|---|---|---|
| **P1** | **后台任务用自建的 `job` 表**，不引入任务队列软件 | 一张表即可满足 FR-PLAT-07；以后业务数据与任务能在同一事务中写入 |
| **P2** | **单台服务器上也运行两个 API 容器** | 更新时逐个替换，用户不中断；同时让多实例规则一直受到检验 |
| **P3** | 模块边界用一个自写的小检查脚本，**不用 `import-linter`** | “只能引用别的模块的 `service`”这条规则，它没有直接的写法；自写脚本可同时检查依赖方向 |
| **P4** | 备份用阿里云官方 `ossutil` 上传，存储桶放曼谷（`ap-southeast-7`） | 工具只在备份时使用，不进入后端依赖 |

## 2. 结构

### 2.1 后端

```text
services/api/
├── app/
│   ├── main.py  config.py  cli.py  export_openapi.py
│   ├── core/
│   │   ├── db.py  clock.py  errors.py  request_context.py  logging_setup.py  retry.py
│   │   ├── health.py            # /api/v1/health/live、/api/v1/health/ready
│   │   └── jobs/                # models.py  repository.py  service.py  registry.py
│   ├── domain/  modules/  integrations/   # 空包
│   └── workers/loop.py          # 领取、续租、回收、定时
├── tools/check_boundaries.py
├── alembic/versions/0001_baseline.py
└── tests/  unit/  integration/  concurrency/
```

登录相关的 `cookies`、`password_service`、`email`、`locks`、`storage` 等到用到它们的变更再复制，本次不带入无人使用的代码。

### 2.2 `job` 表

| 字段 | 说明 |
|---|---|
| `id` | `uuidv7()`，PostgreSQL 18 自带 |
| `kind`、`payload` | 任务类型与参数（jsonb，不放个人信息） |
| `status` | `queued`、`running`、`done`、`failed` |
| `run_at` | 最早执行时间，重试时推后 |
| `attempts`、`max_retries` | 已执行次数；默认重试 3 次，即最多执行 4 次 |
| `lease_token`、`lease_until` | 当前持有者与到期时间 |
| `dedupe_key` | 唯一，可空；定时任务为“类型@计划时间” |
| `last_error`、`created_at`、`finished_at` | 错误只记类型，不记内容 |

执行规则：

1. 用 `FOR UPDATE SKIP LOCKED` 领取，写入新的 `lease_token`，租约 60 秒，随即提交。
2. 执行期间每 20 秒续租一次。续租失败说明已被别人接手，停止执行。
3. 结束时只有 `lease_token` 仍相符才能写结果。
4. 租约过期的 `running` 任务可被重新领取，并计入执行次数，避免会使进程崩溃的任务无限循环。
5. 所有时间以数据库时钟为准，避免多台服务器时钟不一致。
6. 定时任务由每个 worker 尝试插入，`dedupe_key` 冲突则忽略。停机期间错过多次时，只补最近一次。

**限制**：进程失去响应超过 60 秒又恢复时，任务可能被执行两次，所以任务代码必须能重复执行。`tenant_id` 由 `tenant-isolation` 变更增加。

### 2.3 平稳停止

1. 部署脚本向一个 API 容器发送 `SIGUSR1`，它的就绪检查改为返回 503，但继续处理请求。
2. 等待 5 秒，Caddy（每 1 秒检查一次）不再向它转发。
3. 停止容器。uvicorn 最多等待 30 秒完成剩余请求；Compose 的 `stop_grace_period` 为 35 秒。
4. 启动新版本，就绪后再替换另一个。

worker 收到停止信号后不再领取新任务，等待当前任务最多 30 秒；没做完的由租约机制接手。

### 2.4 数据库账号

`mrp_migrator` 拥有结构并执行迁移；`mrp_app` 只有数据读写权限。其余账号由后续变更增加。

### 2.5 备份到阿里云 OSS

| 项目 | 做法 |
|---|---|
| 时间 | 每天 03:00（曼谷时间），以及每次迁移之前 |
| 过程 | `pg_dump` → 本机文件 → `ossutil cp` 上传；任一步失败则整体报告失败 |
| 本机保留 | 7 天 |
| OSS 保留 | 35 天，由存储桶的生命周期规则删除 |
| 存储桶 | 私有，曼谷地域，开启版本控制；测试与生产各一个 |
| 服务器权限 | 专用 RAM 用户，**只能上传**，不能读取、列出、删除 |
| 恢复 | 用负责人自己的账号下载，服务器上不保存读取权限 |

密钥放在服务器的 `/opt/mrp/secrets/oss-backup.env`（权限 600），只有备份容器读取：

```text
OSS_ACCESS_KEY_ID=
OSS_ACCESS_KEY_SECRET=
OSS_REGION=ap-southeast-7
BACKUP_BUCKET=
```

已在一次性容器中验证 `ossutil` 2.4.0：能从环境变量读取密钥，能访问曼谷端点，上传失败时返回非零退出码。镜像构建时固定版本并核对 SHA-256。真实上传、只传权限和生命周期规则要等拿到存储桶后验证。

### 2.6 本地端口

API 8020、web-pc 5184、web-admin 5185、数据库 25434，都只绑定本机。启动脚本用 Node 编写，Windows 与 Linux 通用。

## 3. 任务

每个任务先写失败的测试，再写代码，完成后提交一次。

### 第一段：本机可运行

| # | 任务 | 内容 | 验收 |
|---|---|---|---|
| 1 | 仓库 | `git init`；现有文档作为 `develop` 的首次提交；建立 `feat/platform-skeleton`；`package.json`、`pnpm-workspace.yaml`、`eslint.config.js`、`.dockerignore`、`packages/tsconfig` | pnpm 能安装 |
| 2 | 后端工程 | `pyproject.toml`、`config`、日志、请求 ID、错误结构；从 SaiFlow 复制并改名，去掉 LINE 诊断 | AC-PLAT-03～07 |
| 3 | 数据库与健康检查 | `db`、存活与就绪接口、测试数据库的安全检查 | AC-PLAT-01、02、31 |
| 4 | 模块边界 | `check_boundaries.py`；用含违规代码的测试样例检验 | AC-PLAT-08、09 |
| 5 | 迁移与任务表 | Alembic、`0001_baseline`、`job` 的领取、续租、完成、失败、回收 | AC-PLAT-16、17、19 |
| 6 | worker | 循环、定时任务、停止处理；并发测试启动两个真实进程 | AC-PLAT-15、18 |
| 7 | 接口客户端 | 导出 OpenAPI、生成客户端、过期检查 | AC-PLAT-10 |
| 8 | 前端 | `packages/ui`（令牌、主题、字体、共用组件与 hook）；web-pc、web-admin 的首页与语言切换 | AC-PLAT-11～14 |
| 9 | 本地启动 | `pnpm dev`：启动数据库、迁移、API、worker、两个前端；README 步骤 | AC-PLAT-30 |

**检查点 A**：负责人在本机打开两个首页，确认语言切换和状态显示。

**进度（2026-12-27）**：任务 1～9 完成；检查点 A 已通过，负责人能打开两个首页。与原计划的差别：

- 任务 8 只带入首页用到的共用组件。`ConfirmButton`、`useSubmit` 等在第一个用到它们的变更中加入。
- `hypothesis` 在第一个库存变更中加入，目前没有用处。
- AC-PLAT-30：新克隆后安装并启动共 79 秒。当时本机已有数据库镜像和部分依赖缓存，全新电脑会更久，尚未测量。

### 第二段：容器与自动检查

| # | 任务 | 内容 | 验收 |
|---|---|---|---|
| 10 | 镜像与 Compose | 后端、前端、备份镜像；两个 API、一个 worker、数据库、Caddy；数据库不发布端口 | 整套启动 |
| 11 | 平稳停止 | §2.3；持续发送读写请求，同时替换实例 | AC-PLAT-20 |
| 12 | 备份与恢复脚本 | 备份、保留 7 天、恢复检查；用假的上传命令测试成功与失败 | AC-PLAT-27～29 |
| 13 | CI | 后端、前端、契约、脚本、整套五组检查；凭据扫描；AC 覆盖检查；`apps/e2e` 用 Playwright 打开两个首页 | AC-PLAT-25 |

**检查点 B**：CI 全部通过，代码合并到 `develop`。

**进度（2026-12-27）**：任务 10～13 完成，CI 全部通过，等待负责人同意合并。

- 逐个替换实例时持续发送约 1.3 万个读写请求，无一失败；反向试验（停掉两个实例 8 秒）能发现失败。目前没有写接口，“写请求”是发往后端、由后端返回 404 的 POST。
- 成功的健康检查不写访问日志，因为入口每秒检查一次。
- AC-PLAT-24、29 依赖部署脚本，在任务 14 补测试；`scripts/check-ac-coverage.mjs` 中标为待办。

### 第三段：测试环境

| # | 任务 | 内容 | 验收 |
|---|---|---|---|
| 14 | 部署脚本 | CI 检查、备份、迁移、逐个替换、健康检查；先用假环境测试，再在容器中实测 | AC-PLAT-22、24、29 |
| 14a | 本机测试环境 | `pnpm deploy:local`，见 [DEP-001](../../../docs/deployment/Local-Test-Environment.md) | 两个首页可访问 |
| 15 | 服务器 | `deploy.yml`（自动与手动部署、分支检查）、初始化服务器、配置 OSS、首次部署 | AC-PLAT-21、26 |
| 16 | OSS 实测 | 真实上传；确认服务器账号读取和删除被拒绝；下载后恢复 | AC-PLAT-27、28、32 |

**负责人决定（2026-12-27）**：目前没有云服务器，测试环境先用本机 Docker Desktop。任务 14 与 14a 先做；任务 15、16 等服务器与 OSS 到位。`deploy.yml` 和服务器初始化脚本无法在没有服务器时验证，所以一并留到任务 15。

与规格的差别：本机测试环境需手动执行部署命令，也不上传备份，因此 AC-PLAT-21、26、32 尚未满足。规格不改，任务 15、16 完成后才归档本变更。

**负责人决定（2026-12-28）**：测试环境部署到与 SaiFlow 共用的 `dev-saiflow-01`，由 SaiFlow 的 Caddy 转发；生产服务器在开发完成后购买。做法见 [DEP-002](../../../docs/deployment/Server-Deployment.md)。任务 15 因此可以进行；任务 16 仍等 OSS。

**检查点 C**：测试环境可访问，写 `verification.md`，归档。

第一、二段不需要服务器；第三段等服务器、域名和 OSS 到位。若等待较久，先把前两段作为已完成的工作合并，不阻塞下一个变更。

## 4. 不自动测试的场景

| 场景 | 方法 |
|---|---|
| AC-PLAT-21、26、32 | 在测试环境人工执行，记录结果 |
| AC-PLAT-30 | 在新克隆的目录计时一次 |

其余场景都有自动测试，测试名包含 AC 编号；`scripts/check-ac-coverage.mjs` 检查有无遗漏。

## 5. 风险

| 风险 | 处理 |
|---|---|
| “改名即可用”的 SaiFlow 文件实际不能直接运行 | 逐个文件带测试复制 |
| Windows 不支持 asyncio 信号处理和 `SIGUSR1` | 本地开发用 Ctrl+C 停止；平稳停止只在 Linux 容器中测试 |
| 数据库与备份服务器不在同一家云 | 流量走公网 HTTPS，上传耗时计入部署时间，在任务 16 测量 |

## 6. 需要负责人提供

第三段之前：测试服务器、两个域名（办公端、平台后台）、OSS 存储桶与 RAM 用户。
