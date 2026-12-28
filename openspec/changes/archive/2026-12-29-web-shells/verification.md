# web-shells 验证记录

日期：2026-12-29。后端测试 198 项通过，1 项只能在 Linux 运行；前端组件测试 133 项通过；浏览器测试 11 项通过。CI 见 [PR #7](https://github.com/aibaba-go/mrp-monorepo/pull/7)。

## 验收标准

48 条都有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-COM-14～20、22～26、31；AC-IAM-43 | `apps/web-pc/src/App.test.tsx` |
| AC-COM-27～30 | `packages/ui/src/forms/forms.test.tsx`；页面中的行为见成员页、角色页测试 |
| AC-COM-32；AC-IAM-44～48、59 | `apps/web-pc/src/features/identity/account.test.tsx` |
| AC-COM-21；AC-IAM-49～52、56 | `apps/web-pc/src/features/identity/members.test.tsx` |
| AC-IAM-53～55 | `apps/web-pc/src/features/identity/roles.test.tsx` |
| AC-IAM-56～58；AC-COM-29 | `services/api/tests/` 的 `test_members.py`、`test_http.py` |
| AC-ADM-12～17 | `apps/web-admin/src/App.test.tsx` |
| AC-COM-24、33、34；AC-PLAT-11～13 | `apps/e2e/tests/`，使用真实后端 |
| AC-PLAT-14 | `packages/ui/src/i18n/catalog.test.ts` |

组件测试使用假后端，不能发现前后端不一致。为此另有一条浏览器测试走完主流程：开通公司 → 手机上接受邀请 → 邀请成员 → 换角色 → 停用 → 用运营人员生成的链接重设口令。

到期时间（8 小时、30 分钟）没有真的等待：到期后的页面行为用“会话已不存在”模拟，到期规则本身由 `identity-and-members` 的后端测试验证。

## 其他检查

| 检查 | 结果 |
|---|---|
| 200 名成员 | 从点击菜单到全部显示约 0.35 秒，打开对话框约 0.2 秒（本机） |
| 首次打开的下载量（gzip） | 办公端 318 KB，成员页另加约 61 KB；平台后台 373 KB。不含字体 |
| 1280 与 390 像素宽 | 没有整页横向滚动 |
| 其他网站嵌入页面 | 两个网站都返回 `frame-ancestors 'none'`，由 `scripts/tests/stack.sh` 检查 |

## 过程中发现并修正

自动测试与代码自查发现，均已修正并补测试（标 * 的只在浏览器测试中验证）：

- 登录框弹出时，点“Email”会选中下层表单的输入框。
- 对话框打开后，光标不在第一个输入框中。*
- 浏览器报告断网时，页面一直显示加载中，不说明原因。
- 断网时打开尚未下载的页面，整个外壳消失，并误报服务器出错。*
- 编辑角色时使用列表中的旧数据，保存会撤销他人刚做的修改。
- 请求进行中可以取消对话框，看似取消，实际已执行。
- 对话框中填写的内容，按 Esc 会直接丢失。
- 只有“删除成员”权限的成员，会看到他不能执行的操作。为此，能读取可授予角色的权限增加了“删除成员”（FR-IAM-20）。
- 退出后按浏览器的“后退”，会让重新登录的用户再次退出。

## 部署

| 环境 | 结果 |
|---|---|
| 本机 Docker Desktop | 合并前部署，全部浏览器测试通过，日志没有错误 |
| 开发环境 | 合并后自动部署（`c9ae53c`），两个网站正常 |

## 未包含

- 泰文与中文：新增文字目前只有英文（负责人决定）。`REQUIRE_TRANSLATIONS=1 pnpm test` 列出缺少的条目。
- 发信服务尚未配置，邀请与重设链接需要手工转交。
