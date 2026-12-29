## MODIFIED Requirements

### Requirement: FR-PLAT-10 每日备份
系统 SHALL 每天备份一次数据库，在本机保留 7 天，并复制到阿里云 OSS 的独立存储桶保留 35 天。每次备份 SHALL 包括一份逻辑备份和一份可用于按时间点恢复的物理备份。服务器使用的 OSS 账号 SHALL 只能上传，不能读取或删除备份；被覆盖或删除的内容 SHALL 在存储桶中再保留 14 天。复制失败时 SHALL 保留本机备份并报告失败。部署时 SHALL 先备份再迁移；备份失败时 SHALL NOT 迁移。

#### Scenario: AC-PLAT-27 可以恢复
- **GIVEN** 一份每日备份
- **WHEN** 恢复到空数据库
- **THEN** 恢复成功，迁移版本与备份时一致

#### Scenario: AC-PLAT-28 复制失败
- **GIVEN** 备份桶不可写
- **WHEN** 每日备份运行
- **THEN** 本机备份保留，本次运行报告失败

#### Scenario: AC-PLAT-32 服务器不能删除云端备份
- **GIVEN** 云端已有一份备份
- **WHEN** 使用服务器上的 OSS 账号读取或删除它
- **THEN** 两个操作都被拒绝，备份仍在

#### Scenario: AC-PLAT-29 备份失败时不迁移
- **GIVEN** 部署包含数据库迁移，且部署前的备份失败
- **WHEN** 部署运行
- **THEN** 部署停止，数据库结构不变

## ADDED Requirements

### Requirement: FR-PLAT-23 持续归档
系统 SHALL 把数据库的变更持续上传到 OSS；上传正常时，已提交的数据 SHALL 在 5 分钟内到达云端。上传失败时 SHALL 保留待上传的内容，恢复正常后自动补传，数据库 SHALL 继续工作。

#### Scenario: AC-PLAT-64 五分钟内到达云端
- **GIVEN** 归档正常运行
- **WHEN** 提交一条数据，之后没有其他操作
- **THEN** 5 分钟内，从云端恢复的数据库中有这条数据

#### Scenario: AC-PLAT-65 上传中断后补传
- **GIVEN** OSS 无法访问，期间提交了数据
- **WHEN** OSS 恢复访问
- **THEN** 期间的变更自动补传，没有缺失；中断期间数据库可以正常读写

### Requirement: FR-PLAT-24 按时间点恢复
系统 SHALL 提供一条命令，把云端备份恢复到指定时间点或最新状态。恢复 SHALL 写入空的数据目录，不改动已有数据库。早于最早备份、或晚于已归档内容的时间点 SHALL 被拒绝并说明原因。

#### Scenario: AC-PLAT-66 恢复到误删之前
- **GIVEN** 10:00 有一条数据，10:05 它被误删
- **WHEN** 恢复到 10:03
- **THEN** 恢复出的数据库中有这条数据

#### Scenario: AC-PLAT-67 目标不是空目录
- **GIVEN** 目标数据目录中已有数据库
- **WHEN** 运行恢复命令
- **THEN** 命令拒绝运行，已有数据库不变

#### Scenario: AC-PLAT-68 没有可用的备份
- **GIVEN** 指定的时间早于最早的物理备份
- **WHEN** 运行恢复命令
- **THEN** 命令失败，并说明没有该时间之前的备份

### Requirement: FR-PLAT-25 备份监测
上传停止超过 5 分钟时，归档服务 SHALL 显示为异常，此时的部署 SHALL 停止且不迁移数据库。系统 SHALL 每天在服务器之外从云端实际恢复一次测试环境的备份；最新备份超过 26 小时、归档停止超过 1 小时、归档内容有缺失或恢复失败时 SHALL 通知负责人。

#### Scenario: AC-PLAT-69 归档异常时不部署
- **GIVEN** 归档服务无法上传
- **WHEN** 部署运行
- **THEN** 部署停止，数据库结构不变

#### Scenario: AC-PLAT-70 备份过旧
- **GIVEN** 云端最新的物理备份是 27 小时前的
- **WHEN** 每日检查运行
- **THEN** 检查失败，并说明备份的时间

#### Scenario: AC-PLAT-71 归档内容缺失
- **GIVEN** 云端的变更日志中间缺少一段
- **WHEN** 恢复到最新状态
- **THEN** 命令失败，并说明从哪里开始缺失

#### Scenario: AC-PLAT-72 归档已停止
- **GIVEN** 每日备份之后，变更日志不再到达云端，超过 1 小时
- **WHEN** 每日检查运行
- **THEN** 检查失败，并说明云端最后一笔数据的时间
