# data-import 验证记录

日期：2026-12-30。

## 验收标准

全部有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-COM-42～44、52 读取与写出文件 | `services/api/tests/unit/test_import_files.py` |
| AC-COM-08、09、41、43～51、53、54 | `services/api/tests/integration/test_imports.py` |
| 页面 | `apps/web-pc/src/features/imports/imports.test.tsx` |
| 真实后端：导入、下载结果、改正后再导入、BOM | `apps/e2e/tests/imports.spec.ts` |

## 人工查看

本机开发环境，2990 行物料：检查 124 秒，写入 122 秒，结果为 2984 行新增、6 行有错，与文件一致。页面显示进度，可以离开后继续。

## 已知限制

- 每行约 40 毫秒（每行执行与页面保存相同的规则）。3000 行的文件检查加写入约 4 分钟。
- 工艺路线不能导入。
