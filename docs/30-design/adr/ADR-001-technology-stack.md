---
doc_id: ADR-001
title: "ADR-001 — 技术选型"
type: adr
status: accepted
version: 1.0.0
updated: 2026-12-27
related: [DES-001, DES-002]
doc_source: manual
---

# ADR-001 — 技术选型

## 背景

要做的是面向泰国中小制造企业的多租户 MRP 产品。它对技术的主要要求是：

1. 强事务和并发控制：一次操作同时改库存、生产和采购；
2. 精确的十进制计算；
3. MRP 运算与排程是 CPU 密集型；
4. 业务规则多、生命周期长，重构要安全；
5. 团队能长期维护，并尽量复用已有成果。

前两点主要由数据库和领域设计决定，PostgreSQL 都能满足。语言影响的主要是第 3～5 点。

## 选项

| 选项 | 优势 | 劣势 |
|---|---|---|
| **A. Python + FastAPI**（SaiFlow 栈） | 登录、部署、CI、前端主题、开发流程都有现成做法；与 SaiFlow 共用一套技能 | 静态类型弱；CPU 密集计算慢，需进程池 |
| **B. C# / .NET** | 静态类型、原生 `decimal`、多线程计算；企业系统生态成熟。贵司 `saiflow-integration-v2` 已是 .NET 项目 | 不能复用 SaiFlow 后端代码；Web 部分要重新搭底座 |
| **C. Java + Spring** | 与 B 相近，ERP 案例多 | 与现有项目都不重合 |
| **D. TypeScript 全栈**（原设计） | 前后端共用公式；原设计文档可直接照做 | 偏离 SaiFlow；十进制靠库；CPU 密集计算同样会阻塞 |
| **E. 基于 ERPNext 二次开发** | BOM、生产、库存、采购、CRM、财务已有；有开源的泰国税务应用 | 界面和流程受框架约束；原型与现有设计大部分作废；升级和多租户运维方式由框架决定；GPLv3 义务需律师确认 |

关于 E，已查到的情况：

- ERPNext 采用 GPLv3，独立的 Frappe CRM 采用 AGPLv3（[Frappe 许可说明](https://docs.frappe.io/legal/others/license-and-trademark)）。
- 泰国应用 `erpnext_thailand` 覆盖增值税、预扣税、PND3/PND53 报表；商店页面标注支持 v15，是否支持 v16 未确认（[应用页面](https://cloud.frappe.io/marketplace/apps/erpnext_thailand)）。
- Odoo 也是类似路线，但高级排产、主计划、车间功能在收费的企业版中（[版本对比](https://www.odoo.com/page/editions)）。

## 决策

负责人于 2026-12-27 确认：由 SaiFlow 同一团队开发，选用 Python。

**采用 A：Python + FastAPI + PostgreSQL + React + Ant Design。**

只看技术、从零开始，B（.NET）更适合 ERP。但它的优势集中在类型安全和计算性能，这两点在 A 中可以用较小代价弥补；而改用 B 会失去 SaiFlow 已验证的底座。

弥补措施：

| 弱点 | 措施 |
|---|---|
| 静态类型弱 | `domain/` 与各模块 `service.py` 启用 pyright strict，CI 强制 |
| 计算慢 | MRP 与排程写成纯函数。实测 1 万条需求的 MRP 约 0.8 秒，在 worker 中运行；单张生产单排程不到 1 毫秒，可在请求中运行（[验证结果](../Tech-Validation.md)） |
| 性能仍不够 | 只替换这一个纯函数模块（如用 Rust 扩展），其余不动 |

## 何时改变决定

| 情况 | 改选 |
|---|---|
| 目标变为尽快给少数几家工厂上线，而不是做自有品牌的 SaaS 产品 | E |

建议在动手开发前，用已有的 ERPNext 镜像把“报价 → 订单 → MRP → 采购与生产 → 发货”走一遍。目的有两个：确认自研确有必要，并为 MRP 功能找一个对照。

## 后果

- 取代原设计的 ADR-0003、0005、0006、0013、0014，以及 0001 的目录位置。财务相关决定见 [ADR-002](./ADR-002-finance-boundary.md)。
- 公式只在后端实现，页面预览要多一次请求。
- PostgreSQL 的表结构与约束不依赖语言，将来更换后端语言时可以保留。
