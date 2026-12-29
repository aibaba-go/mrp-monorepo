# cost-estimate 验证记录

日期：2026-12-29。

## 验收标准

全部 14 条都有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-CST-01～03、05、09～13，AC-VEN-21 | `services/api/tests/integration/test_costing.py` |
| AC-CST-04～08、AC-VEN-21 的规则 | `services/api/tests/unit/test_costing.py`、`test_purchasing.py` |
| 业务算例 GC-CST-02、08，GC-MFG-02，GC-PUR-01、02 | `services/api/tests/golden/test_golden.py` |
| 页面部分 | `apps/web-pc/src/features/costing/costing.test.tsx` |
| 主流程，用真实后端 | `apps/e2e/tests/costing.spec.ts` |

后端测试 471 项通过，1 项只能在 Linux 运行；前端组件测试 242 项通过；浏览器测试 17 项通过。

## 自查中发现并修正

- 没有汇率的条款之间不比较价格，会选中较贵的一条。
- 每次可做少于 1 个时（一个要做多次），成本只算了一次。
- 很小的用量先舍入成 0，再乘以单价，成本变成 0 且没有提示。
- 极端的汇率会使物料的采购条款页面报错。
- 已删除的 BOM 仍可估算，且可能形成循环，得到错误的数量。
- 输入 `1,500` 会被当作 1 和 500 两个数量；现在拒绝并说明。
- 一次估算读取两次汇率，中间被修改时结果前后不一致。
