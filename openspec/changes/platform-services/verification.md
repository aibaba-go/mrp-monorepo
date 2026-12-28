# platform-services 验证记录

日期：2026-12-29。后端测试 272 项通过，1 项只能在 Linux 运行；前端组件测试 146 项通过；浏览器测试 12 项通过。

## 验收标准

34 条都有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-IAM-60～71 | `services/api/tests/integration/test_action_log.py`；页面见 `apps/web-pc/src/features/history/log.test.tsx` |
| AC-COM-01、02、05、37、39；AC-PLAT-55～63；AC-SET-04、05、09～11 | `services/api/tests/integration/test_conventions.py` |
| AC-COM-05、38；AC-PLAT-55 的页面部分 | `apps/web-pc/src/features/identity/roles.test.tsx` |
| AC-COM-35、36 | `apps/web-pc/src/features/history/log.test.tsx` |
| BR-GEN-012、GC-GEN-04 | `services/api/tests/unit/test_search.py` |

操作日志的主流程和两人同时修改，另在 `apps/e2e` 中用真实后端验证。编号、事件和翻页还没有业务模块使用，用测试中的样例表验证。

## 100 万条日志的速度（本机，一家公司）

目标为 400 毫秒（原 NFR-02）。

| 操作 | 耗时 |
|---|---|
| 打开、翻到第 2,000 页、按动作或操作人筛选 | 20～75 毫秒 |
| 操作人清单 | 17 毫秒 |
| 在一个月内搜索名称 | 约 130 毫秒 |
| 在全部日志中搜索名称 | 410～790 毫秒，**超过目标** |

按每天 500 次操作计算，100 万条约需 5 年。届时再为名称增加文字索引；目前不加，因为它会拖慢每一次写入。

## 过程中发现并修正

- 公司第一次邀请管理员后换一个邮箱，旧邀请被删除却没有记录。
- “忘记写日志”的检查看不到批量语句，现已包括。
- 特殊的日期或字符会使日志接口报服务器错误。
- 后台进程清理旧标记时，会让同一公司的其他事件等待。
- 编号的“下一个号码”可以改小，已删除记录的号码会被再次使用；现在同一前缀只能增大。
- 保存冲突时，“保留我的内容并保存”进行中可以关闭对话框，之后输入的内容会丢失。
- 名为 `inactive` 的角色在日志中被显示成“已停用”。
- 输入年份途中，日期筛选会多次查询。

## 说明

- 新文字目前只有英文（负责人决定）。
- 日志保留 24 个月的清理尚未做，见 `proposal.md`。
