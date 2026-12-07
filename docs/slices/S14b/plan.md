# S14b 门店地图 v2 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 后端（STR）

- 新表 `str.layout_floor`（store_id, code, name, sort）：唯一 (store_id, code)。
- `str.layout_element` 加列 `floor`（编号，非空，默认 `1F`）、`shape`（可空，CHECK 只有 TABLE 可非空、取值 RECT/ROUND）、`rotation`（整数，默认 0，CHECK 0~345 且 15 的倍数）；`kind` 的 CHECK 加 ROOM/STAIRS/PLANT/DESK/WINDOW，列宽 8 够用。
- 迁移 0042：建表、加列、改 CHECK；给每家已有门店插入 `1F 一楼`（S14b-AC-01）。元素楼层不加外键（整张替换时先删后插，校验在服务层），保持模块内简单。
- `schemas.py`：`LayoutFloorIn/Out`、`LayoutElementIn` 加 floor/shape/rotation；`LayoutIn.floors`（1~5）。`LayoutOut.floors`。
- `service/layout.py`：校验与保存楼层；读时没有楼层的店（理论上不会）返回默认 `1F`。审计 after 加 floors 数。
- GAM `FloorOut` 加 `floors`（从 STR 公开接口读，不读表）。
- 种子：新库两层。

## 2. 前端

- `make api` 重新生成类型。
- 后台：`components/FloorMap` 支持楼层切换、圆形、旋转、新元素样式（颜色用 TDesign / 令牌变量）；`LayoutEditor` 加楼层页签、新元素、形状、旋转。
- 小程序 `components/FloorMap`：楼层分段切换（`.seg`）、圆形、旋转、新元素样式。

## 3. 测试

- `tests/str/test_layout.py`：AC-02、AC-03；迁移测试或升级脚本断言 AC-01（沿用现有迁移测试方式）。
- `tests/gam/test_floor.py`：AC-04。
- 冒烟：后台 M-04 加楼层并保存（AC-05）。

## 4. 文档

- erd.md（layout_floor、layout_element 新列）、modules.md、SPEC 路线表与 §14、CHANGELOG、open-questions（楼层上限、旋转步长、画布不分层配置）。
