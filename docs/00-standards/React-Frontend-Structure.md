---
doc_id: STD-006
title: "前端结构"
type: standard
status: active
version: 1.5.0
updated: 2026-12-29
doc_source: manual
---

# 前端结构

适用于 `apps/*` 与 `packages/*`，以 SaiFlow 的 STD-006 为底本。

## 1. 应用

```text
apps/web-pc/src/
├── main.tsx  App.tsx  services.ts
├── routes/              # 路由表、按需加载、权限守卫
├── layout/              # 当前公司、菜单
├── components/          # 多个模块共用、但只属于本应用的组件
├── features/<module>/   # 模块的页面、组件、hook；对外只经 index.ts
├── i18n/                # 本应用的文字
└── test/                # 测试用的假后端
```

模块名与后端一致。

## 2. 共享库

| 包 | 内容 |
|---|---|
| `@mrp/tsconfig` | TypeScript 配置 |
| `@mrp/ui` | 设计令牌、Ant Design 主题、字体，以及两个以上应用都用到的组件与 hook |
| `@mrp/api-client` | 由后端 OpenAPI 生成的客户端，以及请求头、错误转换等公共处理 |

SaiFlow 的 `services/api.ts`、`errors`、`useSubmit`、`i18n`、`ConfirmButton` 等在各前端之间是逐份复制的（文件头注明 “copied, not shared”）。本项目的 web-pc 与 web-admin 都用 Ant Design，这些代码**从一开始就放进 `packages/`**。

`@mrp/ui` 中写新页面时会用到的部分：

| 需要 | 使用 |
|---|---|
| 页面标题与操作按钮 | `PageHeader` |
| 加载中、读取失败、重试 | `QueryView` |
| 表单提交，出错说明显示在字段旁 | `useFormSubmit` 与 `ErrorAlert` |
| 对话框，关闭后焦点回到原按钮 | `useDialog` 配合 `FormDialog`、`ConfirmDialog`、`LinkDialog` |
| 分页列表，条件与排序写在地址中 | `useListState`、`ListFilters`、`SearchField` 与 `DataList` |
| 数量与金额 | 输入用 `DecimalField`，显示用 `useDecimal`；金额至少 2 位小数 |
| 两人同时修改 | `conflictIn` 与 `ConflictDialog`，办公端已包含在下面的 `RecordPage`、`RecordDialog` 中 |
| 新建时的提交编号 | `useSubmissionKey` |
| 时间 | `useMoment`、`useDay`；不用浏览器自己的格式，泰文下会显示佛历 |
| 离开前提醒未保存 | `useUnsaved`（`FormDialog` 已包含） |

办公端 `components/` 中：

| 需要 | 使用 |
|---|---|
| 一条记录的整页表单：只保存修改过的内容、冲突、删除与恢复 | `useRecordEditor` 与 `RecordPage`，写法见 `VendorEditor` |
| 短列表或子记录的对话框，含冲突处理 | `RecordDialog`、`RowActions` |
| 从可能很长的列表中选一条，边输入边搜索 | 表单中用 `RecordField`，筛选栏用 `RecordSelect` |
| 整数、百分比、国家 | `WholeField`、`PercentField`、`CountryField` |
| 客户与供应商共有的联系人、币种、付款期限 | `party.tsx` |

办公端的页面用 `useCompany()` 取得当前公司的 `api`、`can`、`key`、`path`，不自行传公司编号。新页面加入 `routes/` 与 `layout/menu.ts`，两处写同一个权限。

## 3. 约定

1. 服务端数据用 React Query；全局状态用 zustand；其余用组件状态。列表的筛选、排序、分页写在 URL 中。
2. 只通过 `@mrp/api-client` 调用接口，不手写 URL 和类型。
3. 不实现业务公式。金额、日期预览调用后端，防抖 300 毫秒。
4. 数量和金额从接口到界面一直是文本，不转成 `number` 计算。
5. 文字全部放在 i18n，支持泰文、英文、中文；以英文定义键。缺少泰文或中文时显示英文；`REQUIRE_TRANSLATIONS=1 pnpm test` 列出全部缺少的条目。
6. 颜色只从 `@mrp/ui` 取，业务代码不写色值。
7. 写操作一次只发一个请求，并带幂等键。
8. 拖动操作必须有键盘或表单的替代方式。
9. 单元测试与源文件同目录，用 Vitest 与 Testing Library；主流程用 Playwright。
10. 页面不做定时刷新：自动请求会使会话永不到期（BR-IAM-003）。
11. 日历与甘特图自研，放在 `features/schedule/`；甘特图只渲染可见行。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.5.0 | 2026-12-29 | 增加客户与供应商的共用字段（FR-CRM-01、02） |
| 1.4.0 | 2026-12-29 | 增加办公端的共用组件（FR-VEN-01、FR-ITM-07） |
| 1.3.0 | 2026-12-29 | 增加列表筛选、排序与数值的组件（FR-ITM-01、14） |
| 1.2.0 | 2026-12-29 | 增加列表、冲突与提交编号的组件（FR-COM-01、11、FR-PLAT-21） |
| 1.1.0 | 2026-12-29 | 目录与共享组件改为实际做法；翻译可以后补；不做定时刷新（FR-COM-16～22） |
| 1.0.0 | 2026-12-27 | 初版 |
