# manufacturing-orders 验证记录

日期：2026-12-30。

## 验收标准

| AC | 测试文件 |
|---|---|
| AC-MFG-01～03、06～09、14～19 | `services/api/tests/integration/test_manufacturing.py` |
| 页面 | `apps/web-pc/src/features/production/production.test.tsx`、`purchasing/requirements.test.tsx` |
| 每晚核对能发现生产单的错误 | `services/api/tests/integration/test_stock_check.py` |
| 真实后端：客户订单 → 需求清单 → 两层生产单 → 完工 → 可发货 | `apps/e2e/tests/production.spec.ts` |

## 已知限制

- 成本更正只影响仍在库存的成品，已用掉或发出的不变。
- 完工数量须大于 0；整批报废时先入库再报废。
- 加工成本按计划时间计算，工序报工后再按实际。
- 开始日期由人填写，排程加入后自动安排。
