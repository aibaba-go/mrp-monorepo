# quotations 验证记录

日期：2026-12-29。

## 验收标准

全部 18 条都有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-INQ-13～28、AC-SET-15 | `services/api/tests/integration/test_quotations.py` |
| AC-INQ-29（迁移与新公司的权限相同） | `services/api/tests/integration/test_database.py` |
| 金额规则；业务算例 GC-SAL-01～03 | `services/api/tests/unit/test_sales.py`、`tests/golden/test_golden.py` |
| 页面部分 | `apps/web-pc/src/features/crm/quotations.test.tsx` |
| 主流程，用真实后端 | `apps/e2e/tests/quotations.spec.ts` |

测试数量见 PR。计算速度（本机开发模式，每个产品 10 个零件、2 档数量）：5 个产品约 0.05 秒，50 个约 0.3 秒。

## 自查中发现并修正

- 改了加价率或币种后立即采用建议价，会填入上一次的结果。
- 同一询价有两份已接受的报价时，撤回一份会使询价误变为“已报价”。
- 发出时遇到冲突，确认对话框仍留在后面，再点一次会发出没有看过的内容。
- 没有工艺路线或缺少提前期时没有提示，成本看起来是完整的。
- 客户资料改了没有保存时仍可新建报价，会用旧的折扣与币种。
- 询价的报价超过 10 份时，其余的没有显示也没有提示。
- 撤回接受后，日志中查不到客户当时选了哪一档。
- 在对话框中新建报价后，没有打开新报价。
