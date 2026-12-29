## ADDED Requirements

### Requirement: FR-ITM-04 使用后不能修改单位
物料已有采购条款时，单位 SHALL NOT 能修改，因为已有的价格和数量以该单位计。以后的 BOM、批次和单据 SHALL 同样锁定单位。

#### Scenario: AC-ITM-24 有采购条款的物料
- **GIVEN** 单位为 `kg` 的物料有一条采购条款
- **WHEN** 把单位改为 `pcs` 并保存
- **THEN** 保存被拒绝，原因显示在单位处；删除该条款后可以修改
