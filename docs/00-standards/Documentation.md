---
doc_id: STD-001
title: "文档标准"
type: standard
status: active
version: 1.0.0
updated: 2026-12-27
doc_source: manual
---

# 文档标准

合并自 SaiFlow 的 STD-001（文档写法）与 STD-007（文件来源）。

## 1. 写法

1. 一份文档讲一件事，超过约 500 行就拆分。
2. 同一内容只写一次，其他地方用链接。
3. 需求一条只描述一个可测行为；用具体数字，不用“快速”“友好”等词。
4. 用简体中文；代码名、状态值、泰文示例保留原文。
5. 多个对象有多个属性时用表格。
6. 正在生效的文档不留 TBD；未决问题放进“待定”表，写明何时前决定。

## 2. 文件头

```yaml
---
doc_id: DES-001          # 唯一，不复用
title: "标题"
type: index | standard | prd | requirement | design | adr | guide
status: draft | active | accepted | deprecated
version: 1.0.0
updated: YYYY-MM-DD
doc_source: manual       # manual | generated
related: [ADR-001]       # 可选
---
```

正文以一句用途说明开头，以版本记录结尾。`docs/` 不写测试条数、部署记录，它们属于变更的 `verification.md`。一次性的技术验证报告（如 DES-003）除外。

## 3. 哪些文件不能手改

| 路径 | 来源 | 修改方法 |
|---|---|---|
| `docs/30-design/openapi.json`、`packages/api-client/src/generated/` | 后端代码 | 改后端，再运行 `pnpm generate:api-client` |
| `.agents/skills/openspec*`、`.claude/skills/openspec*` | OpenSpec CLI | `openspec update` |
| `openspec/specs/` | 变更归档 | 新建变更；只有 Purpose 段可直接修改 |

## 4. ADR

放在 `docs/30-design/adr/ADR-nnn-<名称>.md`，依次写：背景、选项（表格）、决策、后果、何时改变决定。已接受的 ADR 不改结论；要推翻时新写一份，并把旧的标为 `deprecated`。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0.0 | 2026-12-27 | 初版 |
