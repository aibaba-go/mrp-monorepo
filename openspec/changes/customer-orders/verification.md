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

## 已知限制

- 预订、货物状态与看板随 `bookings` 加入；订单确认书 PDF 单独做。
