---
name: mrp-requirements
description: MRP 需求分析纪律。编写或审查 proposal 与 delta spec 时使用，配合 openspec-propose。
---

# MRP 需求分析

## 输入

- `docs/30-design/Overall-Design.md`，以及 `Design-Review.md` 中该模块的问题
- 已有的 `openspec/specs/`
- 原设计 `D:\aibaba\MRPEasy-ByCraftanything\app\docs` 的模块、规则、状态机、页面，以及 `app\src` 中的原型行为

原型有而文档没写的行为，在 proposal 中列出，由负责人决定是否采用。

## 要求

- 编号沿用原设计，新增的往后编；格式见 STD-003。
- 每条需求只描述一个可测行为，使用 SHALL/SHOULD/MAY。
- 每条需求至少一个场景，数字写具体值。
- 计算类需求先有 `BR-*` 和 `GC-*` 算例，算例由懂业务的人确认。
- 有疑问就记为 open question。

## 产物

只有 `proposal.md` 与 `specs/<capability>/spec.md`。完成后运行 `openspec validate <change> --strict`。
