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

## 自查中发现并修正

- 删去最后一个未收的行后，采购单仍停在“已下单”。
- 未收货时物料改为入库或不入库：收货出错，或到的货不入库。现在拒绝，并列出这些采购单。
- 多录的实到数量在撤销收货后仍留在采购单中，凭空多出的货被分给订单。
- 只在行上写日期的采购单，列表没有日期，也不标逾期。
- 按换算得出的建议数量可能为 0 或略少于需要的。
- 没有负责人的筛选与修改；预计到货的批次显示了没有意义的库位。
- 库存页增加列后，在 1280 宽的屏幕上整页横向滚动（浏览器测试发现）。
- 没有库位、编号同时被他人使用时服务器出错。

## 已知限制

- 需求清单、再订货清单随 `requirements` 加入；采购单 PDF 单独做。
- 收货后费用变化不会改变已入库的成本，可在批次页改正单位成本。
