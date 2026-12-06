# S13c 对局记录与配件检查 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 后端

- SES：`service/stats.py` 新增 `tablemates(session, user_id) -> Tablemates | None`（当前桌位会话 ID、桌位 ID、其他已绑定顾客的 user_id 与座位号）。
- GAM：models 三张表；`service/matches.py`（选项、记一局、列表与统计、改自己的结果、移出 / 删除、注销处理）；`service/inspections.py`（设置、扫描、手动发起、完成、取消、列表）；`jobs.py` 加 `gam.inspection.sweep`（每小时）；hooks 的 `USER_DELETED` 加对局处理；api。
- 在桌次数：数 GAM 自己的 `table_placement`（placed_at 晚于上次检查）。
- 送修复用 `copies.change_status`（自动开维修记录、写审计和事件）。
- 测试：`tests/gam/test_matches.py`（AC-01~03、06）、`tests/gam/test_inspections.py`（AC-04、05）。

## 2. 小程序

- 顾客端 C-18 我的对局（列表、统计、记一局表单、改自己结果、不是我 / 删除）；C-11、C-06 加入口。
- 店员端 S-16 配件检查（任务列表、清点、完成 / 取消）；S-06 库存页加"发起配件检查"；店员"更多"加入口。

## 3. 后台

- M-06 规则配置中心加「配件检查」设置分页。

## 4. 文档

- assets.md 新增配件检查与对局记录规则；erd、events（无新事件）、permissions（无新权限）、IA（C-18、S-16、M-06）；open-questions；SPEC；CHANGELOG；CLAUDE.md；operations 定时任务。
