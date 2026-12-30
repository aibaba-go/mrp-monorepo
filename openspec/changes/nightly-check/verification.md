# nightly-check 验证记录

日期：2026-12-30。

## 验收标准

| AC | 测试文件 |
|---|---|
| AC-INV-50～54 | `services/api/tests/integration/test_stock_check.py` |
| AC-INV-50：正常使用后没有差异 | 库存、预订、采购的每个测试结束时都核对 |
| AC-INV-51：13 种损坏各能被发现 | 同上文件，逐一改坏数据 |
| AC-PLAT-43～46 | `services/api/tests/integration/test_isolation.py` |
| AC-INV-53 页面 | `apps/web-pc/src/features/inventory/inventory.test.tsx`、`apps/web-admin/src/App.test.tsx` |

## 已知限制

- 告警规则（日志中的错误 → 通知）随监控一起设置；目前靠平台后台的标记。
- 核对时间固定为泰国时间 02:00，等公司可以选择时区后再按公司调整。
