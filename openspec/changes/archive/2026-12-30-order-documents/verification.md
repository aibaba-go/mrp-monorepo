# order-documents 验证记录

日期：2026-12-30。

## 验收标准

| AC | 测试文件 |
|---|---|
| AC-DOC-15、17～19 | `services/api/tests/integration/test_documents.py` |
| AC-DOC-17、18 的文字与真实 PDF | `services/api/tests/unit/test_pdf.py` |
| 页面按钮 | `apps/web-pc/src/features/crm/orders.test.tsx`、`purchasing/purchases.test.tsx` |
| 真实后端下载采购单 | `apps/e2e/tests/purchases.spec.ts` |

报价单不变：16 种报价内容（两种语言、草稿与正式、单档与多档）在改动前后的 HTML 与样式的 SHA-256 相同。

## 自查中发现并修正

- 供应商多送货后，再下载的采购单把实收数量印成了订购数量。
- 负责人改名或离开、单位改名后，已发出的单据会变。
- 改名后，文件标题与默认语言会变。

## 已知限制

- 分批收货后，采购单按收货拆成的行打印。
- 泰文用词待泰国同事审核。

## 部署

2026-12-30：本地 Docker 上 26 项浏览器测试通过，并用部署的镜像生成泰文采购单与英文确认书，检查了版面；合并为 `7ea0182`。
