# S10b 门店地图、想玩清单、审计查询与系统状态 — 方案（plan）

> 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 后端

- STR：`models.LayoutElement`、`Store.layout_version`；迁移 0026；`service/layout.py`（`get_layout`、`save_layout`）；`GET/PUT /str/layout`。
- SES：`queries.table_states(session) -> dict[table_id, "BUSY" | "HELD"]`（只读，modules.md 登记）。
- GAM：`models.Wishlist`；迁移 0027；`service/floor.py`（组合 STR 桌位 / 布局 / 营业时间、SES 状态、在桌记录）；`service/wishlist.py`（加入、移除、列表、提醒扫描、注销删除）；`jobs.py`（`gam.wishlist.remind` 每 5 分钟，main 导入）；`hooks.py` 订阅 `USER_DELETED`；作品详情加 `in_wishlist`。
- PLT：`service/audit.py` 加导出；`service/system.py`（状态、重新投递）；`api.py` 加接口。迁移版本由 `alembic_version` 表读取（PLT 只读）。

## 前端

- 小程序：`components/FloorMap`（缩放渲染）；C-01 重写；新页 `customer/C04Wishlist`；C-03 想玩按钮；C-11 入口；`services/games.ts` 加接口。
- 后台：`components/FloorMap.tsx`（显示）、`pages/store/LayoutEditor.tsx`（编辑）；Store.tsx 加分页；M-01 加地图卡片；Audit.tsx 改筛选、加导出；system 页加状态卡片。

## 测试

- `tests/str/test_layout.py`（AC-01）、`tests/gam/test_floor.py`（AC-02）、`tests/gam/test_wishlist.py`（AC-03、04）、`tests/plt/test_audit_export.py`、`tests/plt/test_system.py`（AC-05、06）。
- 冒烟：C-01 地图、M-04 编辑器保存、C-04、M-12 导出、M-13 状态。

## 风险

- 地图编辑器的拖动在不同浏览器上的指针事件：用 pointer events + 吸附，数值输入兜底。
- 首页轮询：30 秒一次，单店规模可以接受。
