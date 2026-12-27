---
name: mrp-conventions
description: MRP 仓库的通用约定。在本仓库写代码、写方案或审查代码前使用；叠加在 OpenSpec 与 SuperPowers 之上。
---

# MRP 通用约定

先读 `AGENTS.md`（硬规则在 §4）和 `AI-WORKFLOW.md`；本 skill 不重复其内容。

方案写 `openspec/changes/<change>/plan.md`，验证写同目录的 `verification.md`，不写入 `docs/superpowers/`。

## 写代码前自查

- 这项改动对应哪个 FR、AC、BR？有没有算例？
- 改库存时，加锁顺序是否为：排程锁 → 物料锁 → 单据 → 批次 → 预订？
- 有没有测试覆盖：无权限、其他公司的数据、并发？
- 两台服务器同时运行这段代码，结果是否仍然正确？
- 迁移执行后，上一版代码是否还能运行？
- 从 SaiFlow 复制时，是否看过 `docs/30-design/Project-Baseline.md` 的“不能照抄”？
