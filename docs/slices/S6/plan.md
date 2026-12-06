# S6 在桌、归位与游玩中心 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 1. 后端

- **迁移 0015 `gam_placement`**：`game_copy` 状态约束加 ON_TABLE / TO_RESHELVE；新建 `table_placement`、`component_manifest`、`maintenance_record`。
- **GAM `service/placements.py`**（新）：`place`、`reshelve`、`list_placements`、`my_placements`、`to_reshelve_count`、`on_table_released`（订阅处理）、`end_for_maintenance`；扩展兼容检查 `_compat_warnings`。
- **GAM `service/upkeep.py`**（新）：配件清单、维修记录；`change_status` 送修 / 离开维修时调用自动开 / 关记录。
- **GAM `hooks.py`**（新）：`@subscribe("gam.placement", "TABLE_RELEASED")`；`app.main` 与测试导入。
- **依赖方向 GAM → SES**：用 SES 公开接口 `lock_open_session(table_id)`（新增，`FOR UPDATE`，与释放互斥）、`get_active_seat(user_id)`。SES 不导入 GAM：桌况页面另调 `/gam/placements` 合并显示。
- **SES**：`release_if_empty(..., moved_to_table_id=None)`，换桌移空时把目标桌放进 `TABLE_RELEASED` payload。
- `copies.py`：状态机补 ON_TABLE / TO_RESHELVE；`CopyOut` 加 `table_id/table_code`（批量查最后一条在桌记录）；`get_copy` 带在桌历史、配件、维修；位置历史的桌号用 STR `list_tables`。
- 测试 `tests/gam/test_placements.py` 覆盖 S6-AC-01~12。

## 2. 小程序

- `services/games.ts`：状态文字加在桌、待归位；`STAFF_TRANSITIONS` 同步。
- C-03：带 tag 且我在计时时显示"登记到我的桌"（显示这盒当前位置），结果带提示。
- C-06：本桌在桌桌游卡片 + "扫盒子登记"（`scanAndOpen`，只打开页面）。
- S-03：在桌桌游卡片（归位、改桌在 S-06），"登记桌游"跳 S-05 选择模式（`?pick=<table_id>`）。
- S-05：页签加在桌、待归位（带数量），待归位多选批量归位；`pick` 模式点行即登记到该桌。
- S-06：登记在桌 / 改桌（选开台的桌）、归位；配件清单、维修记录。

## 3. 后台

- M-05 库存详情：状态色与转换补全；配件清单编辑；维修记录列表、新增、编辑、结束；在桌历史。

## 4. 风险

- 订阅异步：释放后的短时间内桌游仍显示在桌（秒级），可接受。
- 释放与登记并发：登记锁住 OPEN 会话行，释放也锁同一行，二者串行。
