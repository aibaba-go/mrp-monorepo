# customer-orders 验证记录

日期：2026-12-30。

## 验收标准

全部有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-SAL-01、15～33、35 | `services/api/tests/integration/test_orders.py` |
| AC-SAL-34 | `services/api/tests/integration/test_database.py` |
| 页面 | `apps/web-pc/src/features/crm/orders.test.tsx` |
| 真实后端：报价 → 订单 → 确认 → 改用新 BOM → 修改 → 取消 | `apps/e2e/tests/orders.spec.ts` |

## 自查中发现并修正

- 已删除的草稿订单页面上没有“恢复”按钮。
- 生成订单的同时，他人改选报价的数量或删除客户：订单得到旧的数量，或属于已删除的客户。
- “改用当前版本”会清掉现在没有 BOM 的物料原来的记录；之后新增的行又回到报价时的旧版本。
- 自动填入的 THB 售价在换成其他币种后仍保留。
- 没有任何行的订单，误提示“看不到价格”。

## 已知限制

- 预订、货物状态与看板随 `bookings` 加入；订单确认书 PDF 单独做。
