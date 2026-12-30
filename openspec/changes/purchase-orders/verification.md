# purchase-orders 验证记录

日期：2026-12-30。

## 验收标准

全部有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-PUR-01～04、08～10、16～27，AC-SAL-06 | `services/api/tests/integration/test_purchase_orders.py` |
| AC-PUR-28 | `services/api/tests/integration/test_database.py` |
| 页面 | `apps/web-pc/src/features/purchasing/purchases.test.tsx` |
| 真实后端：条款 → 采购单 → 下单 → 分两次收货 → 撤销 → 订单可发货 | `apps/e2e/tests/purchases.spec.ts` |

集成测试的每一项结束时都核对：预计到货与未收的行一致；没有重复预订；订单状态与货物一致；流水与批次一致。

## 已知限制

- 需求清单、再订货清单随 `requirements` 加入；采购单 PDF 单独做。
- 收货后费用变化不会改变已入库的成本，可在批次页改正单位成本。
