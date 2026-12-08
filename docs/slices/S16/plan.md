# S16 桌游库首页：即将到店、最新到店、首页展示与顾客评分 — 方案（plan）

> 更新：2026-12-08 · 规格：[spec.md](spec.md)

1. 迁移 `gam`：`game_title` 加 `arrival_status`、`ship_on`、`ship_precision`、`arrived_on`；新表 `title_rating`（`store_id, title_id, user_id` 唯一，`stars` 1~5）。
2. `gam/service/showcase.py`：设置读写（`plt.config` 版本化，`gam.showcase`）、游玩次数 / 人气 / 评分统计、`library_home`。
3. `gam/service/ratings.py`：资格判断（`ses.user_seats` 的桌位会话 × 在桌记录，或对局参与）、打分 / 撤销、汇总、结账后候选、注销删除（接到想玩清单的注销处理旁）。
4. `catalog`：作品字段与校验、顾客列表排除即将到店、`TitleBrief` / `TitleDetail` 新字段；`copies.create_copies` 自动到店。
5. 接口 + `make api`；后端测试 `tests/gam/test_showcase.py`、`test_ratings.py`、到店状态。
6. 后台：作品编辑表单加「到店状态」；M-06 规则加「桌游库」页签（首页展示）。
7. 小程序：`C02Games` 改首页；新页面 `C19AllGames`、`C20Upcoming`；C-03 众筹提示与评分；结账结果页打分弹窗；`services/games.ts` 文字格式化与单元测试。
