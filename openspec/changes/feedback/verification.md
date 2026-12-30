# feedback 验证记录

日期：2026-12-31。

## 验收标准

| AC | 测试文件 |
|---|---|
| AC-FBK-01～07，AC-SAL-42 | `services/api/tests/integration/test_feedback.py` |
| 页面 | `apps/web-pc/src/features/feedback/feedback.test.tsx` |
| 真实后端：两次发货 → 反馈 → 补货订单 → 处理完 → 签收 → 关闭 | `apps/e2e/tests/production.spec.ts` |

## 已知限制

- 没有退货入库；返工前先按库存功能处理货物，再关联生产单。
- 不能上传照片，等附件的存储桶（D15）。
- 发货后再更正批次的成本，不改变已发出货物的实际成本。
- 没有入库的行（如服务）实际成本未知，此时不计算毛利率。
