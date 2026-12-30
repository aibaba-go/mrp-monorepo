## MODIFIED Requirements

### Requirement: FR-SAL-09 确认与取消
草稿 SHALL 能确认；至少一行，且物料都已启用。确认时 SHALL 为每个有 BOM 的物料行记下 BOM 与版本：物料与报价相同时用报价的版本，否则用当前版本。之后 BOM 变化时，订单 SHALL 仍显示记下的版本，并说明已有新版本；用户 SHALL 能选择改用当前版本，现在没有 BOM 的物料保留原来的；之后增加的同一物料的行 SHALL 用改用后的 BOM 当前版本。已确认的订单 SHALL 能退回草稿，也 SHALL 能取消；已取消的 SHALL NOT 能再改变。已有货物发出，或有未发出的发货单时，SHALL NOT 能退回草稿或取消，并 SHALL 说明原因。

#### Scenario: AC-SAL-22 固定 BOM 版本
- **GIVEN** 报价发出时 BOM 为版本 1，之后 BOM 改为版本 2
- **WHEN** 由该报价生成订单并确认
- **THEN** 订单行为版本 1，并说明已有版本 2

#### Scenario: AC-SAL-35 改用当前版本
- **GIVEN** AC-SAL-22 的订单
- **WHEN** 选择改用当前版本
- **THEN** 订单行为版本 2，日志中有前后版本

#### Scenario: AC-SAL-23 直接建立的订单
- **GIVEN** 直接建立的订单，BOM 当前为版本 2
- **WHEN** 确认，之后 BOM 改为版本 3
- **THEN** 订单行仍为版本 2

#### Scenario: AC-SAL-24 不能确认
- **GIVEN** 一张没有行的草稿，一张含草稿物料的草稿
- **WHEN** 分别确认
- **THEN** 都被拒绝；后者说明是哪个物料

#### Scenario: AC-SAL-25 取消
- **GIVEN** 已确认的订单
- **WHEN** 取消，再修改或再确认
- **THEN** 状态为“已取消”，后两项被拒绝

#### Scenario: AC-SAL-40 已经发货
- **GIVEN** 一张已发出一部分的订单，一张有未发出的发货单的订单
- **WHEN** 分别取消
- **THEN** 都被拒绝；后者说明发货单的编号

### Requirement: FR-SAL-16 确认后的修改
已确认或可发货的订单 SHALL 能修改内容与各行，条件与确认时相同，并 SHALL 至少保留一行；没有更换物料的行 SHALL 保留记下的 BOM 版本。每次修改 SHALL 写入操作日志。已预订的行改变数量时 SHALL 相应增减预订：减少时先减缺口，再减最晚到货的批次；更换物料或删除行时 SHALL 释放。已发出一部分的行 SHALL NOT 能删除、更换物料，或减少到已发数量以下。全部发出的订单 SHALL NOT 能修改。

#### Scenario: AC-SAL-26 修改数量
- **GIVEN** 已确认的订单，BOM 版本 1；之后 BOM 改为版本 2
- **WHEN** 把数量由 5 改为 8，并增加同一产品的另一行
- **THEN** 原来的行仍为版本 1，新的行为版本 2，日志中有前后内容

#### Scenario: AC-SAL-27 删去所有行
- **GIVEN** 已确认的订单
- **WHEN** 删去所有行并保存
- **THEN** 被拒绝

#### Scenario: AC-SAL-39 减少已预订的数量
- **GIVEN** 订单 15 个，从两个批次预订 10 与 5；另一张订单缺 4 个
- **WHEN** 改为 12 个
- **THEN** 预订为 10 与 2，空出的 3 个给另一张订单

#### Scenario: AC-SAL-41 已发出 4 个
- **GIVEN** 订购 10 个、已发出 4 个的行
- **WHEN** 分别改为 3 个和 8 个
- **THEN** 前者被拒绝；后者成功，预订为 4 个
