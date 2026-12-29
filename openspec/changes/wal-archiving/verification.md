# wal-archiving 验证记录

日期：2026-12-29。

## 验收标准

| AC | 自动测试 |
|---|---|
| AC-PLAT-27、28、64～66 | `scripts/tests/stack.sh`：真实数据库与容器，CI 每次运行 |
| AC-PLAT-28、65、67、68、70 | `scripts/tests/backup.test.sh`、`wal-archive.test.sh` |
| AC-PLAT-29、69 | `scripts/tests/remote-deploy.test.sh` |
| AC-PLAT-32 服务器不能删除云端备份 | **未完成**，等负责人限制账号，见下 |

## 用真实存储桶验证（本机，`database-backup-erp`，目录 `mrp/stack-local`）

`OSS_ENV_FILE=<文件> bash scripts/tests/stack.sh up`，31 项通过：

- 每日备份上传成功，两种备份都能恢复。
- 恢复到误删前的时间点，被删除的数据还在，之后写入的不在。
- 提交一条数据后不做任何操作，3 分钟后从 OSS 恢复，数据已在其中（目标 5 分钟）。
- 时间晚于归档内容时拒绝，并给出最后一笔数据的时间。

上传只使用 `PUT` 请求，因此只需要 `oss:PutObject`。没有写入时，一个日志文件约 0.7 KB。

存储桶已开启版本控制，并设置 `mrp/` 目录的保留规则；读取设置确认生效。

## 遗留

- **AC-PLAT-32 未通过**：负责人提供的账号 `backup-operator` 可以列出、读取和删除备份（用测试对象确认）。因此没有把它放到服务器上，测试服务器仍是 `BACKUP_LOCAL_ONLY=1`。处理步骤见 [DEP-003](../../../docs/deployment/Backup-And-Restore.md)。
- 每日演练 `backup-check.yml` 在 GitHub 填入只读账号后才会真正检查，在此之前只显示警告。
- 以上两项完成之前，仍**不得录入真实客户数据**。
