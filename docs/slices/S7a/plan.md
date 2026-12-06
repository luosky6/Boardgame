# S7a 预约 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 1. 后端

- **新模块 `app/rsv`**：models（`Reservation`）、schemas、service（`reservations.py` 创建 / 修改 / 取消 / 列表；`settings.py` 配置；`links.py` 给 SES 的 `held_tables`、`held_reservation`、`mark_arrived`、`arrivals`）、`hooks.py`（订阅 `ORDER_PAID`、`RESERVATION_ARRIVED`）、`jobs.py`（爽约 / 押金过期，每分钟）、api。registry 登记 schema；main 挂路由、导入 hooks / jobs。
- **依赖方向**：RSV → STR（营业时间、桌位）、IAM（会员码、昵称）、GAM（想玩的作品）、TXN（押金订单、退款、没收、欠款）。GAM 已依赖 SES，SES 不能再导入 RSV：改为 SES 提供 `register_reservation_links` 注册口，RSV 启动时注册预留查询和到店关联（同 `register_bind_check` 的做法）。
- **TXN**：迁移加来源 / 行类型 / `forfeited_at`；公开 `create_deposit_order`、`cancel_deposit`（未付作废）、`refund_deposit`（已付全退，系统操作）、`forfeit_deposit`；日报加 `deposit_forfeited_fen`。
- **SES**：`RegisterIn` 加 `reservation_id`、`confirm_held`；`register_players` 先检查预留，成功后调 `rsv.mark_arrived`；`BoardTable.held`。
- 迁移：`0016 txn_deposit`、`0017 rsv_init`（建 schema 与表）。
- 测试 `tests/rsv/test_reservations.py` 覆盖 S7a-AC-01~11。

## 2. 小程序

- C-10：分页"预约 / 拼团"（拼团在 S7b）；预约表单（日期、时间、时长、人数）、我的预约（状态、取消、修改时间人数、去支付押金）。
- S-09 加"预约管理"入口；新页 S-10：日期切换、列表、代建（含指定桌位、扫会员码关联）、修改、取消。
- S-01：空闲桌显示"已预定 HH:MM · N 人"。S-02：今天待到店的预约列表可选；`SES_TABLE_HELD` 时二次确认后重试。

## 3. 后台

- M-06 增加"预约"分页：设置表单。
- M-08 收入日报加"押金没收"列。
