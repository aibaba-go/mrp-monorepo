# shipping 验证记录

日期：2026-12-30。

## 验收标准

| AC | 测试文件 |
|---|---|
| AC-SHP-01～05、09～13，AC-SAL-40、41 | `services/api/tests/integration/test_shipping.py` |
| AC-DOC-20 | 同上；真实 PDF 由 CI 与浏览器测试生成 |
| 页面 | `apps/web-pc/src/features/shipping/shipping.test.tsx`、`crm/orders.test.tsx` |
| 每晚核对能发现发货的错误 | `test_shipping.py` 最后一项 |
| 真实后端：客户订单 → 生产 → 分两次发货 → 签收 → 已发货 | `apps/e2e/tests/production.spec.ts` |

报价单、订单确认书与采购单的版式代码有改动，报价单的 HTML 与样式摘要在改动前后相同。

## 已知限制

- 拣货在页面上按库位查看，没有拣货单 PDF 与扫码。
- 泰文“ใบส่งของ”等用词待泰国同事审核。
