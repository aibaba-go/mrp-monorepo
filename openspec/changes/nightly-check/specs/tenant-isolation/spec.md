## MODIFIED Requirements

### Requirement: FR-PLAT-16 后台任务的公司
为某家公司创建的后台任务 SHALL 记录该公司，执行时 SHALL 以它为当前公司。不属于任何公司的平台任务执行时 SHALL 没有当前公司。后台进程 SHALL 能领取所有公司的任务；领取任务所用的数据库账号 SHALL NOT 能读写业务数据。该账号 SHALL 能为使用中的每家公司登记定时任务，但 SHALL NOT 能给这种任务带参数，也 SHALL NOT 能读取公司的名称。一家公司 SHALL NOT 能读取其他公司的任务，也 SHALL NOT 能替其他公司创建任务。

#### Scenario: AC-PLAT-43 任务在所属公司中执行
- **GIVEN** 公司 A 与 B 各创建一个任务，任务内容都是读取全部业务数据
- **WHEN** 同一个后台进程依次执行两个任务
- **THEN** 两个任务分别只读到 A 与 B 的数据

#### Scenario: AC-PLAT-44 平台任务
- **GIVEN** 一个不属于任何公司的定时任务
- **WHEN** 它执行时读取业务数据
- **THEN** 读到 0 条

#### Scenario: AC-PLAT-45 领取任务的账号
- **GIVEN** 公司 A 有业务数据和一个待处理任务
- **WHEN** 使用领取任务的账号读取两者
- **THEN** 能读到任务，读取业务数据被拒绝

#### Scenario: AC-PLAT-46 其他公司的任务
- **GIVEN** 公司 B 有一个待处理任务，当前公司为 A
- **WHEN** 读取全部任务，并尝试创建属于 B 的任务
- **THEN** 读不到 B 的任务，创建被拒绝
