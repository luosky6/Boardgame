# S8a 工单、通知与异常 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 1. 后端

- 新模块 OPS（`backend/app/ops/`）：models（`ServiceTicket`、`ExceptionCase`）、schemas、`service/tickets.py`、`service/exceptions.py`、`service/settings.py`、hooks（订阅 GAME_TO_RESHELVE / GAME_RESHELVED / GAME_PLACED / STAFF_CHECKOUT_DEBT / ORDER_PAID / SEAT_WRITTEN_OFF / SEAT_CLOSED / PAYMENT_AMOUNT_MISMATCH / PAYMENT_ON_VOID_ORDER）、jobs（`ops.overtime`）、api。依赖 SES（在桌玩家查询、计费中玩家统计）、STR（营业时间、桌号）、GAM（库存编号），全部经 service 包。
- SES 公开：`seated_table_of_user(user_id)`、`open_sessions_with_active_seats()`（如没有则新增）。
- PLT：`notification` 表与 `service/notify.py` 扩展（站内通知、群机器人适配器 `adapters/group_bot.py`）、`service/realtime.py`（进程内广播，SSE 路由 `/plt/stream`）；订阅者把相关事件转成信号。
- 迁移 0019 `ops_init`（schema ops）、0020 `plt_notification`。
- 测试：`tests/ops/test_tickets.py`、`test_exceptions.py`，`tests/plt/test_notifications.py`、`test_stream.py`。

## 2. 小程序

- 适配层：`realtime`（H5：fetch 流读 SSE；小程序：轮询）、`sound.ding()`。
- C-06 呼叫服务；S-08 消息中心（替换占位）；S-09 未读数与平板模式；TabBar 角标；S-01 实时刷新。

## 3. 后台

- M-06 规则"运营"分页：工单优先级、超时阈值。

## 4. 风险

- SSE 在 Vite/Taro 开发代理与 Nginx 下需关闭缓冲（`X-Accel-Buffering: no`），compose 的 web 配置要确认。
- 进程内广播只适用单实例（ADR 0008 复审条件）。
