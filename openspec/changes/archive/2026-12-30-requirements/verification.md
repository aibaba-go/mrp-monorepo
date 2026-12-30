# requirements 验证记录

日期：2026-12-30。

## 验收标准

全部有自动测试，名称含 AC 编号，由 `scripts/check-ac-coverage.mjs` 检查。

| AC | 测试文件 |
|---|---|
| AC-PUR-05、06、29～33，AC-INV-12、49 | `services/api/tests/integration/test_requirements.py` |
| 页面 | `apps/web-pc/src/features/purchasing/requirements.test.tsx` |
| 真实后端：缺货 → 清单 → 采购单 → 下单 → 清单为空 | `apps/e2e/tests/requirements.spec.ts` |

## 自查中发现并修正

- 他人已生成并下单后，过时的页面仍能按原数量再买一次。
- 被拒绝后，先前输入的数量仍然有效，再按一次就会重复采购。
- 搜索之后再勾选，会丢掉先前勾选的行。
- 应答丢失后重试，会被当作他人已采购，或再买一次。
- 改为自制的物料仍显示原来的供应商，并误标为已晚。
- 没有成本权限的人能从供应商的先后看出谁最便宜。
- 新增采购条款与生成采购单同时进行时可能互相等待。

## 已知限制

- 自制件只能看到，不能直接建生产单；随生产加入。
- 不按 BOM 展开原材料；由 MRP 运算完成。

## 部署

2026-12-30：本地 Docker 上 26 项浏览器测试通过；合并为 `87193f9`。
