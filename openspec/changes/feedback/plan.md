# feedback 实施方案

规格：[`feedback`](./specs/feedback/spec.md)，修改 [`customer-orders`](./specs/customer-orders/spec.md)。

## 1. 设计决定

| # | 设计 | 理由 |
|---|---|---|
| **K1** | 新模块 `feedback`，排在最后；只调用其他模块的 `service` | 其他模块不必知道反馈；撤销发货前由 `main.py` 介绍的函数询问 |
| **K2** | 批次来源由库存流水的第一笔“采购”或“生产”得出，拆分的批次先回到最初的批次 | 不增加列，已有批次也能追溯 |
| **K3** | “已关闭”用 `closed_at`，状态列仍为 `confirmed`、`is_shipped` 仍为真 | 上一版本仍能读取，可以回退（AGENTS 规则 16） |
| **K4** | 关闭、记录反馈、清除签收都先锁订单 | 不会关闭一张刚有新反馈的订单 |
| **K5** | 已关闭的订单不能清除签收；有反馈的发货单不能撤销 | 否则关闭的条件不再成立 |
| **K6** | 补货订单与反馈在同一事务中生成并关联 | 不会留下没有来源的免费订单 |
| **K7** | 实际成本取发货时的领用价值；报价成本为报价时的单位成本 × 订单数量 | 与 BR-SAL 毛利率相同的口径；以后的成本更正不改变已发出的 |
| **K8** | 删除反馈为永久删除，日志保留内容 | 与跟进记录相同 |

每行交期不同时，取晚得最多的一行。

## 2. 接口与迁移

- `/feedback`：列表、新建、查看、修改、删除、`start`、`finish`、`reopen`、`replacement`、`source`。
- `/customer-orders/{id}`：`close`、`open-again`、`comparison`。

迁移 `0023`：新表 `feedback`，`customer_order.closed_at` 可为空；已有角色增加权限。兼容上一版本。
