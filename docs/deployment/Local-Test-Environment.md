---
doc_id: DEP-001
title: "本机测试环境"
type: guide
status: active
version: 1.3.1
updated: 2026-12-29
doc_source: manual
---

# 本机测试环境

没有测试服务器期间，测试环境运行在一台电脑的 Docker Desktop 上（负责人 2026-12-27 决定）。它与服务器使用相同的镜像、Compose 文件和部署脚本。

| | 本地开发 `pnpm dev` | 本机测试环境 `pnpm deploy:local` |
|---|---|---|
| 用途 | 写代码，修改立即生效 | 验收 `develop` 上已通过 CI 的版本 |
| 办公端 | http://127.0.0.1:5184 | http://mrp.localhost:8090 |
| 平台后台 | http://127.0.0.1:5185 | http://mrp-admin.localhost:8090 |
| 数据库 | `mrp_dev` | 单独的一个，互不影响 |
| 关闭窗口后 | 停止 | 继续运行 |

两者可以同时运行。地址只能在这台电脑上打开。

## 部署新版本

```bash
pnpm deploy:local
```

需要 Docker Desktop 已启动、GitHub CLI 已登录、已安装 Python。脚本取 `develop` 的最新提交，确认 CI 通过，构建镜像，再依次备份、迁移、逐个替换后端实例并检查健康状态。任何一步失败都会停止并说明原因。合并前要先看效果时，可以指定提交：`pnpm deploy:local origin/feat/<change>`。

从 Debian 官方源下载很慢时，可以先设置 `DEBIAN_MIRROR`，例如 `http://mirrors.tuna.tsinghua.edu.cn`；软件包有签名校验。

PDF 只能在镜像中生成。`pnpm dev` 在 Windows 上点“PDF”会提示此处无法生成，请用本机测试环境查看。

## 文件与数据

- 部署目录是用户目录下的 `mrp-test`，其中 `.env` 是自动生成的随机口令，**不要删除**：数据库沿用这些口令。新版本需要新的口令时，部署脚本会自动补上。
- 每次部署前的备份在 `mrp-test/backups`，保留 7 天。

在 `mrp-test` 目录中：

| 操作 | 命令 |
|---|---|
| 查看状态 | `docker compose -p mrp-test ps` |
| 查看后端日志 | `docker compose -p mrp-test logs --tail 100 mrp-be-api-1 mrp-be-api-2` |
| 停止，保留数据 | `docker compose -p mrp-test stop` |
| 再次启动 | `docker compose -p mrp-test start` |
| 全部删除，**包括数据** | `docker compose -p mrp-test down -v` |

## 平台运营账号

账号只能用命令建立。在 `mrp-test` 目录中执行，按提示输入至少 12 个字符的口令：

```bash
docker compose -p mrp-test exec mrp-be-api-1 python -m app.cli operator create <用户名>
```

把 `create` 换成 `set-password`、`disable`、`enable`，可重设口令、停用、恢复。本地开发环境用 `node scripts/dev/local-api.mjs operator create <用户名>`。

登录平台后台后，在“Companies”页开通公司，把邀请链接交给对方（没有发信服务时不会自动发邮件）。对方打开链接，建立账号后进入办公端。

要查看或修改某家公司的数据，点击该公司的“Enter”，在新标签页中打开它的办公端。进入、离开和每次修改都会写入该公司的操作日志。

## 与正式测试服务器的差别

- 手动部署，不会在合并后自动更新。
- 没有 HTTPS，默认不上传备份到 OSS（`.env` 中 `BACKUP_LOCAL_ONLY=1`）。
- 不验证外网访问、服务器初始化和每日定时备份。

因此 AC-PLAT-21、26、32 只能在服务器上验证。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.3.1 | 2026-12-29 | 备份可以上传到 OSS |
| 1.3.0 | 2026-12-29 | 说明如何进入客户公司 |
| 1.2.0 | 2026-12-29 | 说明如何开通公司 |
| 1.1.0 | 2026-12-28 | 增加平台运营账号 |
| 1.0.1 | 2026-12-28 | 部署脚本自动补充缺少的口令 |
| 1.0.0 | 2026-12-27 | 初版 |
