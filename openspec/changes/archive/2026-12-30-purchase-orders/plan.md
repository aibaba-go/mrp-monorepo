# purchase-orders 实施方案

规格：[`purchase-orders`](./specs/purchase-orders/spec.md)、[`inventory`](./specs/inventory/spec.md)、[`bookings`](./specs/bookings/spec.md)。

## 1. 设计决定

| # | 设计 | 理由 |
|---|---|---|
| **T1** | 预计到货仍是批次：`quantity` 为 0，另记 `expected_quantity` 与 `expected_on`；页面显示为“预计到货” | 整体设计 §4.3；现有数量、流水与报表不需要区分，上一版也不会把它算作现有 |
| **T2** | 收到一部分时，到的货成为新批次，最早需要的预订随之移动；原批次继续等待其余部分 | BR-PUR-005、P-07 |
| **T3** | 一部分到货的行分成两行，每行一个批次、一个到货时间 | 每次到货可以单独撤销 |
| **T4** | 每次改变后，把未收的行与它们的批次对齐一次（`_follow_lines`），再分配空闲的货 | 下单、修改、收货、撤销共用一处 |
| **T5** | 收货要求版本号 | 两人同时收货时只入库一次 |
| **T6** | 单位成本保留 6 位；入库价值由未舍入的单位成本计算 | A-04：每袋 30,000 个螺丝不丢失价值 |
| **T7** | 加锁：供应商 → 物料的货 → 物料 → 采购单 → 客户订单 | A-01 |
| **T8** | 客户订单另记 `goods_booked`；“备货中”= 全部预订但未全到 | 与 `goods_ready` 相同，不改变上一版读到的状态 |

## 2. 数据模型（迁移 `0018`）

| 表 | 内容 |
|---|---|
| `purchase_order` | 编号、供应商、供应商单号、状态、负责人、币种、汇率、税率、折扣、费用、下单日期、预计日期、备注、总额 |
| `purchase_order_line` | 物料或文字、料号、数量、供应商单位与换算、单价、预计日期、批次、到货时间 |
| `lot` | 增加 `expected_quantity`、`expected_on`；来源增加“采购” |
| `customer_order` | 增加 `goods_booked` |

兼容上一版：新增表与有默认值的列。更新过程中的几分钟内，上一版读取来源为“采购”的批次会出错；只有新版本收货后才会出现这样的批次。

## 3. 接口

| 接口 | 说明 |
|---|---|
| `GET/POST /purchase-orders`、`GET/PATCH/DELETE /purchase-orders/{id}` | 采购单 |
| `GET /purchase-orders/proposal` | 供应商对一个物料的条款 |
| `POST /purchase-orders/calculate` | 正在输入的内容的金额 |
| `POST /purchase-orders/{id}/order`、`reopen`、`cancel`、`restore` | 状态 |
| `POST /purchase-orders/{id}/receive` | 收货 |
| `POST /purchase-orders/{id}/lines/{line}/undo-receipt`、`close` | 撤销收货；其余不会来了 |

## 4. 页面

PG-PUR-01 `/purchase-orders`、PG-PUR-02 `/purchase-orders/:id`、PG-PUR-03 收货对话框；供应商页的采购单；库存、批次、客户订单页的预计到货。

## 5. 任务

| # | 任务 | 验收 |
|---|---|---|
| 1 | 预计到货、采购单、收货、撤销、成本 | AC-PUR-01～04、08～10、16～28 |
| 2 | 页面、浏览器测试、文档、自查 | |
