# requirements 验证记录

日期：2026-12-30。

## 验收标准

全部有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-PUR-05、06、29～33，AC-INV-12、49 | `services/api/tests/integration/test_requirements.py` |
| 页面 | `apps/web-pc/src/features/purchasing/requirements.test.tsx` |
| 真实后端：缺货 → 清单 → 采购单 → 下单 → 清单为空 | `apps/e2e/tests/requirements.spec.ts` |

## 已知限制

- 自制件只能看到，不能直接建生产单；随生产加入。
- 不按 BOM 展开原材料；由 MRP 运算完成。
