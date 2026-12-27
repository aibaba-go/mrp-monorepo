---
doc_id: STD-004
title: "目录结构"
type: standard
status: active
version: 1.0.0
updated: 2026-12-27
doc_source: manual
---

# 目录结构

沿用 SaiFlow 的 STD-004：两条工具链分开，过程与成果分开。标 ○ 的由 `platform-skeleton` 或后续变更建立。

```text
├── AGENTS.md  CLAUDE.md  AI-WORKFLOW.md  README.md
├── .agents/skills/  .claude/skills/   # openspec* 为生成；mrp-* 为本项目手写
├── package.json  pnpm-workspace.yaml  eslint.config.js  ○
├── .github/workflows/                 ○ ci.yml、deploy.yml
├── apps/                              ○
│   ├── web-pc/                        # 办公端，Ant Design
│   ├── web-admin/                     # 平台后台，Ant Design
│   ├── e2e/                           # 端到端测试，Playwright
│   └── shop-floor/                    # V2，Tailwind + shadcn/ui
├── packages/                          ○ api-client、ui、tsconfig
├── services/api/                      ○ 后端，见 STD-005
├── openspec/                          # specs/ 需求正本，changes/ 变更过程
├── docs/
│   ├── 00-standards/
│   ├── 10-product/                    ○ 愿景、流程、术语、权限
│   ├── 20-requirements/               ○ business-rules/、NFR.md
│   ├── 30-design/                     # 设计文档、adr/；ux/、openapi.json ○
│   └── deployment/                    ○ 部署与运维说明
├── scripts/                           ○ deploy、docker、dev、tests
└── temp/                              # 不入库
```

## 规则

1. pnpm 只包含 `apps/*` 与 `packages/*`；Python 命令只在 `services/api/` 内运行。
2. 目录用小写 kebab-case；Python 模块用 snake_case；React 组件文件用 PascalCase。
3. 前端包名 `@mrp/<目录名>`；镜像与 Compose 服务名 `mrp-be-<名称>`、`mrp-fe-<名称>`。`mrp` 是工程代号，将来定品牌时不必改。
4. 新增顶层目录前先修改本标准。

**与 SaiFlow 不同**：没有 `legacy/`；没有 `docs/01-templates/`（模板并入 STD-001）；没有 `docs/40-acceptance/`（验收标准写在 spec 中）；新增 `apps/e2e/`。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0.0 | 2026-12-27 | 初版 |
