# order-documents 实施方案

规格：[`documents`](./specs/documents/spec.md)。

## 1. 设计决定

| # | 设计 | 理由 |
|---|---|---|
| **P1** | 三种单据共用一个版式：`crm/quotation_document.py` 移到 `core/paper.py`，按种类增减栏目 | 采购模块不能引用 CRM 模块；外观一致 |
| **P2** | 报价单的 HTML 与样式一字不变，用改动前后的摘要核对 | 已发出的报价必须逐字节相同（FR-DOC-07） |
| **P3** | 确认或下单时把双方资料存入 `document` 列；退回草稿时清除 | 与报价版本的做法相同 |
| **P4** | 采购单的语言在下载时选择，不在供应商资料中增加字段 | 供应商没有单据语言；按国家推断通常是对的 |
| **P5** | 本次之前已确认的订单没有保存资料，按现在的资料生成 | 开发环境的测试数据，不需要补 |

## 2. 接口与迁移

| 接口 | 说明 |
|---|---|
| `GET /customer-orders/{id}/document` | 订单确认书 |
| `GET /purchase-orders/{id}/document?language=` | 采购单 |

迁移 `0019`：两个可为空的 `document` 列，兼容上一版本。
