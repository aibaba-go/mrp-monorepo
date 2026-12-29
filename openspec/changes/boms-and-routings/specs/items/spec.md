## ADDED Requirements

### Requirement: FR-ITM-06 使用中的物料不能删除
被未删除的 BOM 使用、有未删除的 BOM 或工艺路线、有采购条款的物料 SHALL NOT 能删除，并 SHALL 说明正在使用它的记录。以后的批次和单据 SHALL 同样检查。

#### Scenario: AC-ITM-25 被 BOM 使用
- **GIVEN** Table leg 用于 BO00001
- **WHEN** 删除 Table leg
- **THEN** 被拒绝，并显示 `BO00001 Wooden table`；删除 BO00001 后可以删除

#### Scenario: AC-ITM-26 有采购条款
- **GIVEN** Table top 有 Wood Inc. 的采购条款
- **WHEN** 删除 Table top
- **THEN** 被拒绝，并显示 `Wood Inc.`

#### Scenario: AC-ITM-27 使用中的换算单位
- **GIVEN** BO00001 使用 500 ml 清漆
- **WHEN** 从单位 l 中删除换算单位 ml
- **THEN** 被拒绝，并说明仍在使用
