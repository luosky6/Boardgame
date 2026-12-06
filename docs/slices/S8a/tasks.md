# S8a 工单、通知与异常 — 任务（tasks）

> 更新：2026-12-06 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 OPS 模块骨架、迁移 0019；工单服务（顾客呼叫、店员新建、领取 / 放弃 / 完成 / 取消 / 指派、排序、归位工单订阅）—— 完成标准：S8a-AC-01~05 · 关联 OPS-01~03
- [x] T02 异常服务（事件打开 / 关闭、打烊任务、手工关闭）—— 完成标准：S8a-AC-06、07 · 关联 OPS-09
- [x] T03 PLT 通知中心（迁移 0020、站内通知、群机器人适配器、SSE 广播）—— 完成标准：S8a-AC-08、09；`make api` · 关联 PLT-02、OPS-04
- [x] T04 小程序：适配层 realtime / sound；C-06 呼叫；S-08；S-09 / 标签栏未读；S-01 实时刷新 —— 完成标准：lint、构建通过，手工走通
- [x] T05 后台运营设置；冒烟；文档（erd、events、modules、permissions、open-questions、SPEC）；推送 —— 完成标准：CI 全绿

## 计划外改动

- OPS 工单的输出模型改名 `ServiceTicketOut`：原名 `TicketOut` 与 IAM 的登录票据模型在 OpenAPI 里重名。
- 站内通知已读用 `notification_cursor`（每位店员一个"已读到"时间点）代替 spec 里的逐条 `notification_read`：打开消息中心即全部已读，不需要逐条记录。
- 为不越过模块边界，补了三个公开查询：SES `billing_sessions` / `billing_count`、IAM `staff_names`、GAM `copy_labels`。
- 小程序 H5 开发服务器关闭压缩（`compress: false`），否则 SSE 被缓冲；Nginx 给 `/api/v1/plt/stream` 单独配了不缓冲、长读超时。
- 桌况 S-01 改为实时信号刷新 + 30 秒兜底（原来 10 秒轮询）。
