# nightly-check 实施方案

规格：[`stock-check`](./specs/stock-check/spec.md)、[`tenant-isolation`](./specs/tenant-isolation/spec.md)。

## 1. 设计决定

| # | 设计 | 理由 |
|---|---|---|
| **N1** | 核对语句由各模块提供（`inventory`、`crm`、`purchasing` 的 `checks.py`），`workers/stock_check.py` 汇总 | 每个模块只了解自己的表；生产与财务以后照此加入 |
| **N2** | 每项核对是一条只读语句，不加锁 | 一条语句看到的是同一时刻，不影响正在工作的人 |
| **N3** | 每家公司一个任务，在该公司的隔离范围内执行 | 一家失败只重试一家；不需要能读取所有公司的账号 |
| **N4** | 每家公司只保存最近一次的结果，最多 100 条差异 | 用于提示；历史在日志中 |
| **N5** | 自动测试原有的核对语句改为调用正式的核对程序 | 只有一份规则；每个库存测试都在检验它 |
| **N6** | 不自动更正 | 差异来自程序错误，自动更正会掩盖原因 |

## 2. 接口、命令与迁移

| 项目 | 说明 |
|---|---|
| `GET /stock-check` | 最近一次的结果，仅管理员 |
| `GET /admin/companies` | 增加 `stock_differs` |
| `python -m app.cli check-stock <公司编号>` | 立即核对；有差异时退出码为 1 |
| 迁移 `0020` | 新表 `stock_check`；任务账号的权限。上一版本可继续运行 |
