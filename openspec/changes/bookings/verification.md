# bookings 验证记录

日期：2026-12-30。

## 验收标准

全部有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-INV-03～06、08、42～48，AC-SAL-02、03、36～39 | `services/api/tests/integration/test_bookings.py` |
| 盘点时预订让出的计算 | `services/api/tests/unit/test_inventory.py` |
| 页面 | `apps/web-pc/src/features/crm/orders.test.tsx`、`features/inventory/inventory.test.tsx` |
| 真实后端：预订、缺货、盘点、新货分配、释放、选批次 | `apps/e2e/tests/bookings.spec.ts` |

集成测试的每一项结束时都核对：批次没有重复预订；预订不超过订购；订单状态与货物一致；草稿与已取消的订单没有预订；流水与批次一致。

## 已知限制

- 未到的货、预计可用量随采购单加入；订单看板在采购与生产之后做。
- 每晚检查不变量（FR-INV-18）尚未实现。
