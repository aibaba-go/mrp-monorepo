# bookings 实施方案

规格：[`bookings`](./specs/bookings/spec.md)、[`inventory`](./specs/inventory/spec.md)、[`customer-orders`](./specs/customer-orders/spec.md)。

## 1. 设计决定

| # | 设计 | 理由 |
|---|---|---|
| **T1** | 预订放在 `inventory/bookings.py`；`crm` 通过 `main.py` 登记两个函数：更新订单状态、取订单编号 | `inventory` 在 `crm` 之前，不能直接调用 |
| **T2** | 每行对每个批次一条预订，另有一条没有批次的为缺口；唯一约束把空批次视为相同 | 不会出现重复的行 |
| **T3** | 加锁：物料的 advisory lock → 物料 → 订单（本订单与可能得到货的订单，按 ID 升序）→ 其他 | A-01；所有等待都按同一顺序 |
| **T4** | 保存 `goods_ready`，由货物计算；用不增加版本号的更新写入 | 列表可以筛选；正在编辑的人没有冲突 |
| **T5** | 预订与释放不要求版本号；选批次使用提交标识 | 重复预订没有副作用，重复选批次会多留 |
| **T6** | 盘点少于已预订时先拒绝并列出订单，带 `also_booked` 再提交才执行 | BR-INV-016 |

## 2. 数据模型（迁移 `0017`）

`booking`：物料、批次（可空）、订单、订单行、需要日期、提出时间、数量。`customer_order` 增加 `goods_ready`；页面与接口把“已确认且齐备”显示为 `ready`。

兼容上一版：只新增表与有默认值的列，上一版读到的状态不变。回退到上一版期间取消的订单会留下预订，再次升级后须在批次页释放。

## 3. 接口

| 接口 | 说明 |
|---|---|
| `POST /customer-orders/{id}/book` | 全部行或一行 |
| `POST /customer-orders/{id}/bookings` | 为一行选择批次与数量 |
| `POST /customer-orders/{id}/release` | 全部、一行或一条 |
| `GET /lots/{id}/bookings` | 批次留给了谁 |
| `GET /stock`、`GET /lots` | 增加已预订、缺口、可用量、空闲 |

## 4. 页面

订单页的“Goods”；订单列表、库存、批次、批次详情、物料页的数量；盘点对话框的确认。

## 5. 任务

| # | 任务 | 验收 |
|---|---|---|
| 1 | 预订、释放、自动分配、订单状态 | AC-INV-03～08、42～46，AC-SAL-02、03、36～38 |
| 2 | 页面、浏览器测试、文档、自查 | |
