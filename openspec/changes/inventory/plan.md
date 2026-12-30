# inventory 实施方案

规格：[`inventory`](./specs/inventory/spec.md)、[`data-import`](./specs/data-import/spec.md)。

## 1. 设计决定

| # | 设计 | 理由 |
|---|---|---|
| **T1** | 每个改动先取物料的事务级 advisory lock（多个时按 ID 升序），再锁批次 | A-01；以后收货、预订、生产都从这里开始 |
| **T2** | `lot.unit_cost` 6 位小数，`lot.remaining_value` 2 位；出库价值 = 数量 × 单位成本，最后一次出库取全部余额 | A-04 |
| **T3** | 数量不另存汇总：现有数量由批次合计，过去的数量由流水合计 | 整体设计 §4.3；两者由测试核对 |
| **T4** | `stock_move` 收回 `UPDATE`、`DELETE` 权限；单据用“种类 + ID”表示 | 以后的收货、生产、发货共用 |
| **T5** | 批次引用 `(物料, 单位)` | 与 BOM、采购条款相同的方式锁定单位 |
| **T6** | 没有填写成本时，由 `costing` 注册的函数估算 | `inventory` 在 `costing` 之前，不能直接调用 |
| **T7** | 盘点请求带上页面显示的数量，不同则拒绝 | 不会按过时的差异调整 |
| **T8** | 盘点需要的编号在事务之前按预计数量取好 | A-02：编号不在业务事务中取 |

## 2. 数据模型（迁移 `0015`）

| 表 | 内容 |
|---|---|
| `location` | 编号、备注、删除时间 |
| `lot` | 编号、物料与单位、库位、状态、数量、已用数量、单位成本、剩余价值、来源、分自哪一批、到货时间、备注 |
| `write_off` | 编号、批次、数量、单位成本、价值、类型、原因、状态、时间 |
| `stock_move` | 批次、物料、库位、时间、数量、价值、原因、单据、操作人 |

兼容上一版：只新增表；已有公司各得到库位 `MAIN`，预设角色得到“库存”权限。

## 3. 接口

| 接口 | 说明 |
|---|---|
| `GET /stock` | 按物料的现有或过去库存，附价值合计 |
| `GET/POST /lots`、`GET/PATCH /lots/{id}` | 批次；修改限于单位成本与备注 |
| `POST /lots/{id}/move`、`/lots/{id}/cancel` | 移库；撤销录入 |
| `GET/POST /write-offs`、`POST /write-offs/{id}/undo` | 报废与撤销 |
| `POST /stock-counts` | 盘点数量 |
| `GET /stock-moves`、`GET /stock-movement` | 流水；库存变动 |
| `GET/POST /locations`、`PATCH/DELETE /locations/{id}` | 库位 |

## 4. 页面

PG-INV-04 `/stock`、PG-INV-01 `/lots`、PG-INV-02 `/lots/:id`、PG-INV-06 `/stock-movement`、PG-INV-07 `/write-offs` 与 `/locations`；物料页的批次。

## 5. 任务

| # | 任务 | 验收 |
|---|---|---|
| 1 | 规则、表、批次、移库、报废、盘点、流水 | AC-INV-07、11、15～30、32～34、38～41 |
| 2 | 过去的库存、库存变动 | AC-INV-09、10 |
| 3 | 导入 | AC-INV-36、37 |
| 4 | 页面、浏览器测试、文档、自查 | |
