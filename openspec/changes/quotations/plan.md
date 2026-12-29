# quotations 实施方案

规格：[`quotations`](./specs/quotations/spec.md)、[`company-settings`](./specs/company-settings/spec.md)。

## 1. 设计决定（按负责人 2026-12-28 的授权决定）

| # | 设计 | 理由 |
|---|---|---|
| **R1** | `quotation` 保存不随版本变化的内容，`quotation_version` 保存其余内容；当前版本为编号最大的 | 旧版本完整保留 |
| **R2** | 只有草稿可以修改；冲突检查用 `quotation` 的版本号 | 与其他单据一致 |
| **R3** | 金额只在 `domain/sales.py` 计算；页面输入后防抖调用 `/quotations/calculate` | 前端不实现业务公式 |
| **R4** | 草稿的成本随时重新估算，发出时在同一事务中保存 | 草稿看到的是现在的成本，发出后不变 |
| **R5** | 一行多档时不显示总额，接受时选定一档 | 各档是可选方案，相加没有意义 |
| **R6** | 公司设置没有记录时用初始值，第一次修改时建立 | 不必为已有公司补数据 |

加锁顺序：客户 → 物料 → 询价 → 报价。

## 2. 数据模型（迁移 `0012`）

| 表 | 内容 |
|---|---|
| `quotation` | 编号、客户、询价、标题、负责人、当前版本编号、删除时间、版本号 |
| `quotation_version` | 编号、状态、FR-INQ-09 的内容、汇率、发出时间、未接受原因、总额 |
| `quotation_line` | 顺序、说明、物料、单位、行折扣、BOM 与其版本 |
| `quotation_price` | 顺序、数量、单价、单位成本、成本是否完整、是否选定 |
| `company_settings` | 默认税率、报价有效天数 |

兼容上一版：只新增表和权限。

## 3. 接口

| 接口 | 说明 |
|---|---|
| `/quotations`：列表、新建、读取、修改、删除、`/restore` | |
| `/quotations/{id}/versions/{number}`；`POST …/versions`；`DELETE …/draft` | 旧版本；新版本；放弃草稿 |
| `/quotations/{id}/send`、`/accept`、`/reject`、`/reopen` | 状态 |
| `/quotations/calculate` | 金额；有成本权限时含成本、毛利率、建议价 |
| `/company-settings` | 读取、修改 |

## 4. 页面

| 编号 | 页面 | 地址 |
|---|---|---|
| PG-INQ-03 | 报价列表 | `/quotations` |
| PG-INQ-04 | 报价 | `/quotations/:id` |
| PG-SET-04 | 公司设置 | `/settings/company` |

## 5. 任务

| # | 任务 | 验收 |
|---|---|---|
| 1 | 金额规则、BR-SAL、GC-SAL-01～03 | AC-INQ-16～18 |
| 2 | 公司设置 | AC-SET-15 |
| 3 | 报价、版本、成本 | AC-INQ-13～15、19～29 |
| 4 | 页面、浏览器测试、文档、自查 | 上述各条的页面部分 |
