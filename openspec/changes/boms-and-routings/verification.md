# boms-and-routings 验证记录

日期：2026-12-29。

## 验收标准

全部 26 条都有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-MFD-02、06、10～29，AC-ITM-25、27 | `services/api/tests/integration/test_recipes.py`；用料数量见 `tests/unit/test_recipes.py` |
| AC-ITM-26 有采购条款 | `services/api/tests/integration/test_purchasing.py` |
| AC-MFD-30 已有的公司 | `services/api/tests/integration/test_database.py` |
| 页面部分 | `apps/web-pc/src/features/recipes/recipes.test.tsx` |
| 主流程，用真实后端 | `apps/e2e/tests/boms.spec.ts` |

## 纠正上一个变更

`vendors` 允许删除有采购条款的物料，与原设计 FR-ITM-06 不符。现在拒绝，并说明是哪些供应商。
