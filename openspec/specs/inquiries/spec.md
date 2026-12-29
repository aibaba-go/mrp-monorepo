# inquiries Specification

## Purpose

记录客户要什么、要多少、何时要，以及工程评估做到哪一步，让还没有做过的产品也能先评估、再报价。报价由这里产生，成交与未成交的原因也记在这里。

## Requirements

### Requirement: FR-INQ-01 询价
系统 SHALL 为每个询价保存：编号（留空时自动生成，前缀 `IQ`）、客户（必填）、标题（必填，最多 200 字）、联系人姓名、客户的参考号、收到日期（默认今天，不能晚于今天）、期望交期、负责人（默认新建的人）、备注。客户 SHALL NOT 能在保存后更改。

#### Scenario: AC-INQ-01 新建询价
- **GIVEN** 客户 `Furniture World`，销售 Ann 已登录，公司还没有询价
- **WHEN** 选择客户，填写标题 `200 oak tables` 和一行要求 `Oak table 120 × 60`、数量 200，并保存
- **THEN** 编号为 `IQ00001`，状态为“新建”，收到日期为今天，负责人为 Ann

#### Scenario: AC-INQ-02 已删除的客户
- **GIVEN** 已删除的客户
- **WHEN** 为它新建询价
- **THEN** 被拒绝，原因显示在客户处

### Requirement: FR-INQ-02 询价行与数量
每个询价 SHALL 有 1～100 行，每行有产品要求（必填，最多 2000 字）、单位、1～5 档大于 0 且互不相同的数量，并 SHALL 可以关联一个物料。关联物料后，单位 SHALL 为该物料的单位。

#### Scenario: AC-INQ-03 多档数量
- **GIVEN** 正在编辑的询价行
- **WHEN** 填写数量 500、100、200 并保存
- **THEN** 保存为 100、200、500

#### Scenario: AC-INQ-04 重复的数量
- **GIVEN** 正在编辑的询价行
- **WHEN** 填写数量 100、100.0
- **THEN** 被拒绝，原因显示在数量处

### Requirement: FR-INQ-03 工程评估
系统 SHALL 能从询价行建立草稿物料并关联到该行，名称默认取产品要求的第一行。已关联物料的行 SHALL 显示物料编号、是否草稿，并 SHALL 能打开它的 BOM 与成本估算。建立草稿物料 SHALL 需要新建物料的权限。

#### Scenario: AC-INQ-05 从询价建立草稿物料
- **GIVEN** 一行要求 `Oak table 120 × 60`，单位 pcs，没有关联物料
- **WHEN** 工程师选择建立草稿物料并保存询价
- **THEN** 有一个名称为 `Oak table 120 × 60` 的草稿物料，单位 pcs，该行关联到它

#### Scenario: AC-INQ-06 物料转为正式
- **GIVEN** 关联了草稿物料的询价行
- **WHEN** 该物料转为正式
- **THEN** 询价行仍关联它，不再显示草稿标记

### Requirement: FR-INQ-04 状态
询价的状态 SHALL 为“新建”“评估中”“已报价”“成交”“未成交”之一，由有修改权限的人设定。设为“未成交”时 SHALL 必须填写原因；改为其他状态时原因 SHALL 清空。

#### Scenario: AC-INQ-07 未成交
- **GIVEN** 状态为“已报价”的询价
- **WHEN** 改为“未成交”，不填原因
- **THEN** 被拒绝，原因显示在原因处；填写 `Price` 后保存成功

### Requirement: FR-INQ-05 列表
列表 SHALL 显示编号、标题、客户、状态、收到日期、期望交期、负责人；可按编号、标题、参考号、客户名称搜索，按状态、负责人、客户筛选，按编号、收到日期、期望交期排序，默认最新收到的在前。客户页 SHALL 显示该客户的询价。

#### Scenario: AC-INQ-08 筛选
- **GIVEN** 两个询价，状态分别为“新建”和“评估中”
- **WHEN** 按“评估中”筛选
- **THEN** 只显示后者

#### Scenario: AC-INQ-09 客户页
- **GIVEN** `Furniture World` 有一个询价，`Furniture Alley` 没有
- **WHEN** 打开 `Furniture World`
- **THEN** 显示该询价，可以直接打开

### Requirement: FR-INQ-06 删除与使用中的记录
询价 SHALL 可以删除和恢复。未删除的询价所用的客户和物料 SHALL NOT 能删除，并 SHALL 显示是哪个询价在使用。客户或所用物料已删除时，询价 SHALL NOT 能恢复，并 SHALL 说明是哪一个。

#### Scenario: AC-INQ-10 使用中的客户
- **GIVEN** `Furniture World` 有询价 `IQ00001`
- **WHEN** 删除该客户
- **THEN** 被拒绝，并显示 `IQ00001`；删除询价后可以删除客户

### Requirement: FR-INQ-07 权限
查看、新建、修改、删除询价 SHALL 分别需要询价的相应权限。

#### Scenario: AC-INQ-11 工程师
- **GIVEN** 成员的角色是预设的“工程”
- **WHEN** 登录
- **THEN** 可以查看和修改询价，不能新建或删除

#### Scenario: AC-INQ-12 已有的公司
- **GIVEN** 本次更新之前开通的公司
- **WHEN** 更新完成后，预设“销售”角色的成员登录
- **THEN** 可以新建询价
