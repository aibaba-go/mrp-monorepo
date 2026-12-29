# inquiries 验证记录

日期：2026-12-29。

## 验收标准

全部 12 条都有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-INQ-01～08、10、11 | `services/api/tests/integration/test_inquiries.py` |
| AC-INQ-12（迁移与新公司的权限相同） | `services/api/tests/integration/test_database.py` |
| 页面部分、AC-INQ-09 | `apps/web-pc/src/features/crm/inquiries.test.tsx`、`crm.test.tsx` |
| 主流程，用真实后端 | `apps/e2e/tests/inquiries.spec.ts` |

后端测试 515 项通过，1 项只能在 Linux 运行；前端组件测试 281 项通过；浏览器测试 19 项通过。

## 自查中发现并修正

- 新行的默认单位取了列表第一个（kg），而不是 pcs。
- 删除一行再加回相同内容时，保存失败。
- 服务器拒绝询价行时，页面没有任何提示。
- 冲突后选择保留自己的内容，如果其中一行已被别人删除，就一直无法保存。
- 重复的数量被悄悄去掉，不符合 AC-INQ-04；现在提示。
- 只有询价使用的单位不能删除时，没有说明是哪个询价。
- 询价列表不能按客户筛选；客户页的“全部询价”按名称搜索，会带出别的客户。
- 冲突比较时看不出单位和新关联物料的不同；操作日志中字段名称不对。
- 所有列表：清除筛选后立即排序，已清除的筛选又回来（原有问题）。
