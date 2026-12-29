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

后端测试 438 项通过，1 项只能在 Linux 运行；前端组件测试 236 项通过；浏览器测试 16 项通过。

## 自查中发现并修正

- 恢复旧版本时，如果物料的单位已经改变，2 kg 会变成 2 g。现在拒绝并说明当时的单位。
- 删除物料与恢复使用它的 BOM 同时进行时，可能恢复出含已删除物料的 BOM。
- 没有成本权限的人，把工序换到“等待”类工作中心，会清掉工序成本或费率。
- 他人恢复旧版本后，没有成本权限的人继续保存，成本会无声变为 0；现在提示重新读取。
- 没有成本修改权限的人复制工艺路线时无法保存；现在不复制成本，并在页面说明。
- 他人增加的用料，在冲突处理后显示为一串编号，而不是名称。
- 能看工艺路线、不能看工作中心的人打不开工艺路线。
- 超过 200 个版本时，最早的版本无法查看。
- 一次替换 500 个 BOM 时，检查循环的查询过多。

## 大 BOM 的页面速度（本机，正式构建）

| 用料行数 | 打开 | 输入第一个字 | 保存 |
|---|---|---|---|
| 50 | 0.5 秒 | 42 毫秒 | 0.4 秒 |
| 200 | 1.4 秒 | 63 毫秒 | 1.3 秒 |
| 500（上限） | 3.9 秒 | 109 毫秒 | 3.4 秒 |
