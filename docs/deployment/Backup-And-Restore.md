---
doc_id: DEP-003
title: "备份与恢复"
type: guide
status: active
version: 1.0.1
updated: 2026-12-29
doc_source: manual
related: [DEP-002, ADR-003]
---

# 备份与恢复

目标：服务器损坏或误操作时，最多丢失 5 分钟的数据，4 小时内恢复。

| 内容 | 何时 | 本机 | OSS |
|---|---|---|---|
| 数据库变更日志（WAL） | 有写入时，每 2 分钟以内 | 上传后删除 | `<前缀>/<数据库标识>/wal/` |
| 物理备份 `base-*.tar.zst` | 每天 03:30、每次部署前 | 7 天 | `<前缀>/<数据库标识>/base/` |
| 逻辑备份 `mrp-*.dump` | 同上 | 7 天 | `<前缀>/dump/` |

- 存储桶：`database-backup-erp`（曼谷），本系统只使用 `mrp/` 目录，每个环境一个子目录，如 `mrp/test`。
- OSS 上保留 35 天；被覆盖或过期的版本再保留 14 天。
- 恢复到任意时间点使用“物理备份 + 变更日志”；逻辑备份用于取出个别表。

## 两个 OSS 账号

测试环境已于 2026-12-29 启用上传。

| 账号 | 权限 | 放在哪里 |
|---|---|---|
| `mrp-backup-writer` | 只能上传 | 服务器 `/opt/mrp/secrets/oss-backup.env` |
| `backup-operator` | 只能列出和读取 | GitHub 的 `test` 环境（每日演练），以及负责人的密码管理工具。**不放在服务器上** |

服务器被入侵时，入侵者也无法读取或删除云端备份。

### 建立账号

在阿里云国际站的 RAM 控制台：

1. **权限管理 → 权限策略 → 创建权限策略 → 脚本编辑**，建立两个策略。

   `mrp-backup-write`：

   ```json
   {
     "Version": "1",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": ["oss:PutObject"],
         "Resource": ["acs:oss:*:*:database-backup-erp/mrp/*"]
       }
     ]
   }
   ```

   `mrp-backup-read`：

   ```json
   {
     "Version": "1",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": ["oss:ListObjects", "oss:GetObject"],
         "Resource": ["acs:oss:*:*:database-backup-erp", "acs:oss:*:*:database-backup-erp/mrp/*"]
       }
     ]
   }
   ```

2. **新建用户** `mrp-backup-writer`，只勾选“使用永久 AccessKey 访问”，授予 `mrp-backup-write`。
3. **用户 `backup-operator`**：移除原有的 OSS 权限，授予 `mrp-backup-read`；新建一个 AccessKey，再停用并删除旧的。

### 填入密钥

密钥不要写进聊天、邮件或代码仓库。

服务器（以 root 执行，按 `scripts/deploy/oss-backup.env.example` 填写，`BACKUP_PREFIX=mrp/test`）：

```bash
install -m 600 -o mrp-deploy -g mrp-deploy /dev/null /opt/mrp/secrets/oss-backup.env
nano /opt/mrp/secrets/oss-backup.env
sed -i 's/^BACKUP_LOCAL_ONLY=1/BACKUP_LOCAL_ONLY=0/' /opt/mrp/.env
cd /opt/mrp
docker compose run --rm --no-deps --entrypoint find mrp-wal-upload /wal -name '*.zst' -delete
docker compose up -d --wait mrp-wal-upload && docker compose run --rm mrp-backup
```

其中 `find` 删除此前只存在本机的日志；没有对应的云端备份，它们没有用处。

GitHub（在仓库目录执行，前两条会提示输入密钥）：

```bash
gh secret set OSS_READER_KEY_ID --env test
gh secret set OSS_READER_KEY_SECRET --env test
gh variable set BACKUP_BUCKET --env test --body database-backup-erp
gh variable set BACKUP_PREFIX --env test --body mrp/test
gh variable set OSS_REGION --env test --body ap-southeast-7
gh workflow run backup-check.yml
```

## 是否正常

| 检查 | 方法 |
|---|---|
| 归档服务 | `docker compose ps mrp-wal-upload` 应为 `healthy`；超过 5 分钟没有成功会变为 `unhealthy` |
| 部署 | 归档异常时部署停止，不迁移数据库 |
| 每日演练 | GitHub Actions 的 `Backup check`，每天 05:00 从 OSS 实际恢复一次；失败时 GitHub 发邮件 |

`Backup check` 会把整个数据库下载到 GitHub 的机器，**只能用于测试环境**。

无法上传时，日志文件留在数据盘上，恢复后自动补传，数据库照常工作。长时间中断要留意数据盘空间。

## 恢复

在装有 Docker 的机器上执行，使用只读账号。`reader.env` 的内容与 `oss-backup.env.example` 相同，用完即删。

```bash
docker volume create mrp_restored
docker run --rm --env-file reader.env -v mrp_restored:/var/lib/postgresql \
  --entrypoint restore.sh ghcr.io/aibaba-go/mrp-backup:<版本> "2026-12-29 10:03+07"
```

- 时间必须带时区，曼谷为 `+07`。恢复到最新状态时写 `latest`。
- 只会写入空的数据卷，不影响正在运行的数据库。
- 时间晚于已归档的内容时会拒绝，并说明最后一笔数据的时间。

**只取回误删的数据**：用恢复好的数据卷启动一个临时的 `postgres:18`，查出需要的内容，再人工补回。

**整库替换**（会失去恢复时间点之后的数据，由负责人决定）：

1. `docker compose stop`，并保留原数据卷。
2. 在 `compose.override.yaml` 中把 `pgdata` 指向恢复好的数据卷（`external: true`、`name: mrp_restored`），并加入 `.env` 的 `COMPOSE_FILE`。
3. `docker compose up -d --wait postgres`。如果 `.env` 是新建的，执行 `docker compose exec postgres psql -U mrp_admin -d mrp -c '\password'`，输入 `.env` 中的 `POSTGRES_PASSWORD`。
4. 用 `remote-deploy.sh <版本>` 部署与恢复时间点相符的版本。它会先做一次新的物理备份。

## 存储桶设置

已于 2026-12-29 设置，新存储桶才需要再做：开启版本控制；生命周期规则见 `scripts/deploy/oss-lifecycle.xml`。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0.1 | 2026-12-29 | 测试环境已启用上传 |
| 1.0.0 | 2026-12-29 | 初版 |
