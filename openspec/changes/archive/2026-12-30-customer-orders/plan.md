# customer-orders 实施方案

规格：[`customer-orders`](./specs/customer-orders/spec.md)。

## 1. 设计决定

| # | 设计 | 理由 |
|---|---|---|
| **T1** | 放在 `crm` 模块，独立的 `orders.py`、`order_repository.py`、`order_router.py` | 整体设计 §4.1；与报价互相检查，不需要跨模块回调 |
| **T2** | 加锁顺序：客户 → 物料 → 报价 → 订单 | 与报价相同；撤回接受与生成订单同时进行时只有一个成功 |
| **T3** | 订单行保留 ID，修改时按 ID 对应 | 预订与生产单以后引用订单行 |
| **T4** | 草稿不记 BOM，确认时才记下；引用 `(BOM, 物料)` | 草稿退回后再确认，按同一规则重新取 |
| **T5** | 没有“售价”权限时，接口不返回单价、金额、总额；修改另需该权限 | 仓库与计划需要看订单；操作日志只写“价格已改变”（BR-GEN-016） |
| **T6** | 单位引用 `(物料, 单位)`，已取消的订单也保留 | 历史订单的数量不会改变含义 |

## 2. 数据模型（迁移 `0016`）

| 表 | 内容 |
|---|---|
| `customer_order` | 编号、客户、来源报价与版本、状态、客户采购单号、负责人、联系人、币种、语言、税率、折扣、交期、交货条件、送货地址、付款期限、备注、内部备注、总额、确认时间 |
| `customer_order_line` | 说明、物料、单位、数量、单价、折扣、交期、BOM 与版本 |

兼容上一版：只新增表；预设角色得到“客户订单”权限。

## 3. 接口

| 接口 | 说明 |
|---|---|
| `GET/POST /customer-orders`、`GET/PATCH/DELETE /customer-orders/{id}` | 由客户、报价或已有订单三者之一建立 |
| `POST /customer-orders/{id}/confirm`、`reopen`、`cancel`、`restore` | 状态 |
| `POST /customer-orders/{id}/current-boms` | 改用 BOM 的当前版本 |
| `POST /customer-orders/calculate` | 正在输入的内容的金额 |

## 4. 页面

PG-SAL-01 `/customer-orders`、PG-SAL-02 `/customer-orders/:id`；客户页与报价页的订单。

## 5. 任务

| # | 任务 | 验收 |
|---|---|---|
| 1 | 表、规则、接口 | AC-SAL-01、15～35 |
| 2 | 页面、浏览器测试、文档、自查 | |
