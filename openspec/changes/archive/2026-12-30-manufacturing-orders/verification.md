# manufacturing-orders 验证记录

日期：2026-12-30。

## 验收标准

| AC | 测试文件 |
|---|---|
| AC-MFG-01～03、06～09、14～19 | `services/api/tests/integration/test_manufacturing.py` |
| 页面 | `apps/web-pc/src/features/production/production.test.tsx`、`purchasing/requirements.test.tsx` |
| 每晚核对能发现生产单的错误 | `services/api/tests/integration/test_stock_check.py` |
| 真实后端：客户订单 → 需求清单 → 两层生产单 → 完工 → 可发货 | `apps/e2e/tests/production.spec.ts` |

## 自查中发现并修正

- 移除材料后，空出的货没有分给等待的单据。
- 材料用完后又需要更多，不会再预订，也不出现在需求清单。
- 释放过的材料，完工后永远停在待补扣。
- 补扣时，已移到其他库位的成品没有更正成本。
- 没有 BOM 的自制件也会生成空的生产单。
- 按较早日期完工时，材料的领用仍记在今天。

## 已知限制

- 成本更正只影响仍在库存的成品，已用掉或发出的不变。
- 完工数量须大于 0；整批报废时先入库再报废。
- 加工成本按计划时间计算，工序报工后再按实际。
- 开始日期由人填写，排程加入后自动安排。

## 部署

2026-12-30：本地 Docker 上 27 项浏览器测试通过，每晚核对对其新建的公司没有差异；合并为 `f46b608`。
