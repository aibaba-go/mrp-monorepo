---
doc_id: STD-006
title: "前端结构"
type: standard
status: active
version: 1.0.0
updated: 2026-12-27
doc_source: manual
---

# 前端结构

适用于 `apps/*` 与 `packages/*`，以 SaiFlow 的 STD-006 为底本。

## 1. 应用

```text
apps/web-pc/src/
├── main.tsx  App.tsx  AppConfig.tsx  config.ts
├── routes/              # 路由表、懒加载、权限守卫
├── layout/              # 侧栏、顶栏、语言切换
├── features/<module>/   # 模块的页面、组件、hook；对外只经 index.ts
├── components/          # 本应用的通用组件
└── services/  stores/  hooks/  i18n/  styles/  test/
```

模块名与后端一致。

## 2. 共享库

| 包 | 内容 |
|---|---|
| `@mrp/tsconfig` | TypeScript 配置 |
| `@mrp/ui` | 设计令牌、Ant Design 主题、字体，以及两个以上应用都用到的组件与 hook |
| `@mrp/api-client` | 由后端 OpenAPI 生成的客户端，以及请求头、错误转换等公共处理 |

SaiFlow 的 `services/api.ts`、`errors`、`useSubmit`、`i18n`、`ConfirmButton` 等在各前端之间是逐份复制的（文件头注明 “copied, not shared”）。本项目的 web-pc 与 web-admin 都用 Ant Design，这些代码**从一开始就放进 `packages/`**。

## 3. 约定

1. 服务端数据用 React Query；全局状态用 zustand；其余用组件状态。列表的筛选、排序、分页写在 URL 中。
2. 只通过 `@mrp/api-client` 调用接口，不手写 URL 和类型。
3. 不实现业务公式。金额、日期预览调用后端，防抖 300 毫秒。
4. 数量和金额从接口到界面一直是文本，不转成 `number` 计算。
5. 文字全部放在 i18n，支持泰文、英文、中文；以英文定义键，缺少翻译时测试失败。
6. 颜色只从 `@mrp/ui` 取，业务代码不写色值。
7. 写操作一次只发一个请求，并带幂等键。
8. 拖动操作必须有键盘或表单的替代方式。
9. 单元测试与源文件同目录，用 Vitest 与 Testing Library；主流程用 Playwright。
10. 日历与甘特图自研，放在 `features/schedule/`；甘特图只渲染可见行。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0.0 | 2026-12-27 | 初版 |
