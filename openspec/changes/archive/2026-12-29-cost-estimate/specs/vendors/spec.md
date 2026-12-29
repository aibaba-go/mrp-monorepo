## MODIFIED Requirements

### Requirement: FR-VEN-08 首选条款
“采购”的物料有条款时，系统 SHALL 标出一条首选：优先级最高的；相同时，每个库存单位的价格最低的；再相同时，最早建立的。价格 SHALL 按汇率折算为泰铢后比较；没有汇率的条款排在同一优先级的最后。

#### Scenario: AC-VEN-15 价格相同单位不同
- **GIVEN** 两条优先级都是 10 的条款：每个 12.00；每箱 40 个 400.00
- **WHEN** 打开物料页
- **THEN** 首选为按箱购买的条款

#### Scenario: AC-VEN-16 优先级决定
- **GIVEN** 条款甲：优先级 20，5.00；条款乙：优先级 10，4.00
- **WHEN** 打开物料页
- **THEN** 首选为条款甲

#### Scenario: AC-VEN-21 不同币种
- **GIVEN** 两条优先级都是 10 的条款：12.00 THB；2.10 CNY，1 CNY = 4.85 THB
- **WHEN** 打开物料页
- **THEN** 首选为 CNY 的条款；删除 CNY 的汇率后，首选为 THB 的条款
