# shipping 实施方案

规格：[`shipments`](./specs/shipments/spec.md)，修改 [`customer-orders`](./specs/customer-orders/spec.md)、[`bookings`](./specs/bookings/spec.md)、[`documents`](./specs/documents/spec.md)。

## 1. 设计决定

| # | 设计 | 理由 |
|---|---|---|
| **H1** | 未发出的发货单不锁货：货物仍预订给订单，发货时再核对一次 | 盘点、释放等不受发货单阻挡；货物不在时整单拒绝，说明是哪一行 |
| **H2** | 可发数量减去其他未发出的发货单；物料锁保证两人同时操作时不重复 | BR-SHP-001 |
| **H3** | 发货使用与生产领料相同的领用记录，流水原因另记为“发货” | 撤销时回到原批次、原价值 |
| **H4** | 已发数量记在订单行；“已发货”用单独的标志，状态列仍为 `confirmed` | 上一版本仍能读取，可以回退（AGENTS 规则 16） |
| **H5** | 送货单共用现有单据版式，去掉价格栏 | 外观一致；报价单等输出不变 |
| **H6** | 签收记在发货单上，不增加订单状态 | 一张订单可以分几次发，每次各自签收 |

## 2. 接口与迁移

`/shipments`：列表、`ready`、`shippable`、新建、修改、`ship`、`undo`、`cancel`、`delivery`、`document`。

迁移 `0022`：两个新表，订单与订单行各一列，有默认值；已有角色增加权限。兼容上一版本。
