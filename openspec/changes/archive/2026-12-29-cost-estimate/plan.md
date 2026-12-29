# cost-estimate 实施方案

规格：[`costing`](./specs/costing/spec.md)、[`vendors`](./specs/vendors/spec.md)。

## 1. 设计决定（按负责人 2026-12-28 的授权决定）

| # | 设计 | 理由 |
|---|---|---|
| **C1** | 新模块 `costing`，放在采购与 MRP 之间；只计算，没有自己的表 | 它需要 BOM、采购条款和汇率，任何一个模块都不能同时依赖这三者；报价以后调用它 |
| **C2** | 汇率放在 `settings` 模块 | 采购、估算、报价都要用 |
| **C3** | 计算规则在 `domain/costing.py`，不访问数据库 | 可用原设计的算例直接验证 |
| **C4** | 各级展开沿用 BOM 树的读取方法，先一次读出全部 BOM、条款与工序，再对每个数量计算 | 5 个数量不会重复查询 |
| **C5** | 按层级从上到下累加每个物料的需要量，再计算工序与条款 | 同一部件在多处使用时，工序的准备时间只计一次，条款按合计选择 |

| **C6** | 计算过程不舍入，只在金额和显示时舍入；精确运算集中在 `domain/exact.py` | 很小的用量乘以高单价时，先舍入会变成 0 元 |
| **C7** | 业务算例放在 `tests/golden/` | 按 AI-WORKFLOW §4；算例不得为通过测试而修改 |

## 2. 数据模型（迁移 `0009`）

`exchange_rate`：币种（公司内唯一）、折合泰铢 `numeric(18,6)`。兼容上一版：只新增一张表。

## 3. 接口

| 接口 | 权限 |
|---|---|
| `/exchange-rates`：列表 | `costs:read` |
| `/exchange-rates/{currency}`：设置或清除 | `costs:update` |
| `/boms/{id}/cost?quantity=1&quantity=10` | `boms:read` 与 `costs:read` |

## 4. 页面

BOM 页的“Estimated cost”；`/exchange-rates` 汇率页，在“Purchasing”分组中。

## 5. 任务

| # | 任务 | 验收 |
|---|---|---|
| 1 | 汇率；首选条款按汇率比较 | AC-CST-12、AC-VEN-21 |
| 2 | 计算规则与估算接口 | AC-CST-01～11、13 |
| 3 | 页面、浏览器测试、规则文档、自查 | 上述各条的页面部分 |
