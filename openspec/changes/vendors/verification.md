# vendors 验证记录

日期：2026-12-29。

## 验收标准

全部 21 条都有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-VEN-01～19、AC-ITM-24 | `services/api/tests/integration/test_purchasing.py`；规则见 `tests/unit/test_purchasing.py` |
| AC-VEN-20 已有的公司 | `services/api/tests/integration/test_database.py` |
| 页面部分 | `apps/web-pc/src/features/purchasing/purchasing.test.tsx` |
| 主流程，用真实后端 | `apps/e2e/tests/vendors.spec.ts` |

供应商页与物料页共用保存、冲突、删除和恢复的代码（`web-pc/src/components/useRecordEditor.ts`），从物料页提取；物料页原有的测试没有修改，全部通过。
