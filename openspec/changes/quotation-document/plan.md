# quotation-document 实施方案

规格：[`documents`](./specs/documents/spec.md)、[`company-settings`](./specs/company-settings/spec.md)。

## 1. 设计决定

| # | 设计 | 理由 |
|---|---|---|
| **S1** | WeasyPrint 70，放在 `integrations/pdf.py`；页面内容由 `modules/crm/quotation_document.py` 生成 HTML | 已验证（DES-003 §3）；以后的单据共用引擎与样式 |
| **S2** | 只允许内嵌数据（`data:`）；字体与 Logo 都内嵌；所有文字转义 | FR-DOC-08，防止读取服务器文件或内网地址 |
| **S3** | 完整的 IBM Plex Sans Thai（OFL 许可）随代码保存；镜像另装一种中日韩字体与通用字体，供客户名称等使用 | 前端的拆分字体会使数字不可读（DES-003） |
| **S4** | 发出时把双方资料存为 JSON，Logo 只记编号；`company_logo` 的行不修改，换 Logo 时新增 | 旧版本保持不变，不必保存每份 PDF |
| **S5** | 已发出的版本用 `sent_at` 作为文件时间，编号为文件标识 | 相同内容逐字节相同 |
| **S6** | 先读完数据并结束事务，再在线程中生成；每个进程同时最多 2 份 | 生成约 0.3 秒，不占用数据库连接，也不挡住其他请求 |
| **S7** | Logo 上传时用 Pillow 重新编码并缩小到 600 × 300 以内；依赖见 [ADR-004](../../../docs/30-design/adr/ADR-004-documents-and-pictures.md) | 去掉图片中的其他内容，防止超大图片 |
| **S8** | 没有系统库时返回 503 `pdf_unavailable` | Windows 开发机；页面给出说明 |

## 2. 数据模型（迁移 `0013`）

| 表 | 内容 |
|---|---|
| `company_settings` | 增加公司资料各列、`logo_id` |
| `company_logo` | 类型、内容 |
| `quotation_version` | 增加 `document`（JSON：发出时的双方资料、编号、标题、负责人、单位名称） |

兼容上一版：只新增可为空的列与表。上一版发出的报价没有 `document`，按现在的资料生成；目前只有开发环境的测试数据。

## 3. 接口

| 接口 | 说明 |
|---|---|
| `GET /quotations/{id}/versions/{number}/document` | `application/pdf` |
| `GET`、`PATCH /company-settings` | 增加公司资料；`logo` 为 `data:` 地址 |

## 4. 页面

报价页与旧版本窗口增加“PDF”按钮；公司设置页增加公司资料与 Logo。

## 5. 任务

| # | 任务 | 验收 |
|---|---|---|
| 1 | 公司资料与 Logo | AC-SET-16～18 |
| 2 | 引擎、字体、镜像、CI | AC-DOC-16 |
| 3 | 报价单内容与保存双方资料 | AC-DOC-10～15 |
| 4 | 页面、浏览器测试、看实际输出、自查 | |
