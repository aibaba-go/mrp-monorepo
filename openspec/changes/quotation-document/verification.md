# quotation-document 验证记录

日期：2026-12-30。

## 验收标准

全部 10 条都有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-DOC-10～16 的内容 | `services/api/tests/unit/test_pdf.py`（前半部分，任何电脑） |
| AC-DOC-10～12、15、16 的 PDF 文件 | 同一文件后半部分：只在 CI 和镜像中运行，CI 用 `REQUIRE_PDF` 保证不被跳过 |
| AC-DOC-10、14、15 从发出到下载，含资料变化 | `services/api/tests/integration/test_documents.py` |
| AC-SET-16～18 | 同上，`tests/unit/test_pictures.py` |
| 页面 | `apps/web-pc/src/features/crm/quotations.test.tsx` |
| 真实后端下载，两次文件相同 | `apps/e2e/tests/quotations.spec.ts`（本机测试环境与 CI） |

## 人工查看

在镜像中生成并查看：泰文（含 Logo、行折扣、佛历）、英文草稿（多档、中日文客户名）、60 行分页。元音与声调位置、表头重复、页码均正确。

| 样本 | 大小 | 时间 |
|---|---|---|
| 普通报价单 | 约 28 kB | 0.2～0.4 秒 |
| 100 行 × 5 档，51 页 | 97 kB | 1.7 秒（固定列宽之前为 18.8 秒） |

**未完成**：泰文措辞还没有经过泰国同事审阅，审阅前不要发给真实客户。

## 自查中发现并修正

- 某些手机照片（含第二张图的 JPEG）作为 Logo 上传时系统报错。
- 很大的图片会占用约 460 MB 内存，可能使后端容器被终止。
- 16 位灰度 PNG 变成全白。
- 服务器生成过一次 PDF 之后，会接受残缺的图片作为 Logo（由 CI 发现）。
- 公司的泰文或英文名称按字母猜测，可能印错。
- 还没有单价的草稿也写着“请选择数量”。
- 数量很大时超出表格列。
