# customer-orders

## ADDED Requirements

### Requirement: FR-SAL-19 已关闭的订单
已关闭的订单 SHALL 显示为“已关闭”，SHALL 能在列表中按此状态筛选，SHALL NOT 能修改、取消或退回草稿，但 SHALL 能复制。只要订单仍为已关闭，SHALL NOT 能清除其发货单的签收。

#### Scenario: AC-SAL-42 关闭之后
- **GIVEN** 已关闭的订单 `CO00001`
- **WHEN** 按“已关闭”与“已发货”分别筛选，再修改它，再清除发货单的签收
- **THEN** 只在“已关闭”中出现；修改与清除签收都被拒绝；复制得到新的草稿
