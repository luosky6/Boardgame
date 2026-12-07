# S14c 顾客端页面定稿落地 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 后端（GAM）

- `catalog.available_counts` 旁加 `copy_counts(title_ids) -> {title_id: (on_shelf, on_table)}`，`_briefs` 填 `available_count`、`on_table_count`。
- `floor()` 加 `copies_on_shelf`（GAM 自己的表）。测试补 AC-01、AC-02；`make api`。

## 2. 小程序

- 通用：`components/Cover`（封面图，无图时用名称首字占位）、`components/Sheet`（底部弹层，会员码弹层也可复用外壳）、`.chip` 筛选标签、`.stepper`、`.bottom-bar`。
- `components/StoreMap3D`：CSS 3D 楼板渲染，纯函数 `services/map3d.ts` 计算每个元素的盒子尺寸、高度、颜色类（可测试）。
- 页面按 spec §1 改写，保留现有数据流和接口调用；冒烟依赖的文字按新文案同步更新。

## 3. 测试

- 后端：`tests/gam/test_catalog.py`（或现有目录测试）补在桌计数；`test_floor.py` 补在架总数。
- 小程序：`map3d` 纯函数、楼层空桌计数。
- 冒烟：更新 C-03 盒子标签（不显示编号）、C-01 地图选择器等断言。
