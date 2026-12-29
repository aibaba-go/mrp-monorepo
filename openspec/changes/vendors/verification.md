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

后端测试 397 项通过，1 项只能在 Linux 运行；前端组件测试 214 项通过；浏览器测试 15 项通过。

## 自查中发现并修正

- 没有进价修改权限的人，可以通过修改供应商单位或换算数量改变实际进价。
- 给已有条款加上供应商单位但不填换算数量时，被当作 1；现在要求填写。
- 保存供应商或物料后，同一页上的采购条款仍显示旧的交货天数或“首选”。
- 打开条款对话框后离开页面，不会提醒物料页上未保存的内容。
- 选择供应商时，输入后立即按回车会选中与输入无关的第一项。
- 没有权限或网络出错时，选择框显示“没有找到”。
- 两人同时新增条款，可能超过每个物料 50 条的上限。
- 看不到进价的人，仍能从排列顺序看出哪家更便宜。
- 冲突对话框把未修改的价格显示为本人的修改。

规则调整：`AGENTS.md` 规则 11 允许在列表查询中只读连接其他模块 `service` 公开的表，否则按物料名称搜索条款无法分页。
