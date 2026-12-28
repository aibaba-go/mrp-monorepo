---
doc_id: DEP-002
title: "服务器部署"
type: guide
status: active
version: 1.0.0
updated: 2026-12-28
doc_source: manual
related: [DEP-001, ADR-003]
---

# 服务器部署

| | 测试环境 | 生产环境 |
|---|---|---|
| 服务器 | `dev-saiflow-01`（`38.60.156.234`），与 SaiFlow 共用 | 未购买 |
| 办公端 | https://dev-mrp-app.aibaba.asia | — |
| 平台后台 | https://dev-mrp-admin.aibaba.asia | — |
| 部署 | 合并到 `develop` 且 CI 通过后自动部署 | 只能手动部署 `release` |

负责人 2026-12-28 决定：测试环境部署在 `dev-saiflow-01`，由 SaiFlow 的 Caddy 转发；生产环境使用单独的服务器。

## 测试环境的结构

```text
浏览器 ──HTTPS──> SaiFlow 的 Caddy ──内网 172.16.1.151:18090──> MRP 的 Caddy ──> 两个 API、两个前端
```

- MRP 只占用 `/opt/mrp`、`/data/mrp` 和名称以 `mrp-` 开头的容器，不使用 SaiFlow 的数据库。
- SaiFlow 的 Caddy 停止时，MRP 也无法访问。站点配置在 SaiFlow 仓库的 `scripts/deploy/caddy-sites/mrp.caddy`。
- 每个容器都有内存上限（`compose.behind-proxy.yaml`），避免影响 SaiFlow。

## 系统盘空间

程序镜像存放在系统盘，数据库在 `/data` 数据盘。为避免写满系统盘：

- 可用空间少于 1500 MB 时，部署在改动任何服务之前停止。
- 部署成功后，只保留本次和上一次的 MRP 镜像。SaiFlow 的镜像不受影响。

## 首次设置

已在测试服务器完成。新服务器以 root 执行：

```bash
bash server-bootstrap.sh <部署公钥文件> <办公端域名> <后台域名> [<内网IP:端口>]
```

最后一项只用于与其他系统共用的服务器。脚本建立账号 `mrp-deploy`、`/opt/mrp/.env`（随机口令）和每日 03:30（曼谷时间）的备份。

`mrp-deploy` 只能用密钥登录，但能使用 Docker，**权限相当于 root**，密钥只能放在 GitHub。

GitHub 的 Settings → Environments → `test`：

| 类型 | 名称 | 内容 |
|---|---|---|
| Variable | `VPS_HOST`、`APP_HOST`、`ADMIN_HOST` | 服务器 IP 与两个域名 |
| Secret | `VPS_SSH_KEY` | 部署私钥 |
| Secret | `VPS_KNOWN_HOSTS` | 服务器的主机指纹，须经可信途径核对 |

## 常用操作

以 `mrp-deploy` 或 root 在 `/opt/mrp` 中执行：

| 操作 | 命令 |
|---|---|
| 查看状态 | `docker compose ps` |
| 查看后端日志 | `docker compose logs --tail 100 mrp-be-api-1 mrp-be-api-2` |
| 建立平台运营账号 | `docker compose exec mrp-be-api-1 python -m app.cli operator create <用户名>` |
| 立即备份 | `docker compose run --rm mrp-backup` |
| 检查备份能否恢复 | `bash restore-check.sh backups/<文件>` |
| 回到上一版 | `bash remote-deploy.sh <.env 中的 PREVIOUS_IMAGE_TAG>` |

## 备份到 OSS

目前 `.env` 中 `BACKUP_LOCAL_ONLY=1`：备份只在这台服务器上，服务器损坏时会一起丢失，**因此不要录入真实客户数据**。有了 OSS 之后：

1. 按 `scripts/deploy/oss-backup.env.example` 建立 `/opt/mrp/secrets/oss-backup.env`（权限 600）。
2. 把 `.env` 改为 `BACKUP_LOCAL_ONLY=0`，执行一次备份确认上传成功。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0.0 | 2026-12-28 | 初版 |
