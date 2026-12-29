# cost-estimate 验证记录

日期：2026-12-29。

## 验收标准

全部 14 条都有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-CST-01～03、05、09～13，AC-VEN-21 | `services/api/tests/integration/test_costing.py` |
| AC-CST-04～08、AC-VEN-21 的规则 | `services/api/tests/unit/test_costing.py`、`test_purchasing.py`，含原设计的 GC-PUR-01、GC-CST-08 |
| 页面部分 | `apps/web-pc/src/features/costing/costing.test.tsx` |
| 主流程，用真实后端 | `apps/e2e/tests/costing.spec.ts` |
