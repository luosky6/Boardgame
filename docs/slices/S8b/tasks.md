# S8b 清单、交接班与登记 — 任务（tasks）

> 更新：2026-12-06 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 模型与迁移 0021；检查清单服务与接口；种子模板 —— 完成标准：S8b-AC-01 · 关联 OPS-05
- [x] T02 交接班服务与接口、通知 —— 完成标准：S8b-AC-02、03 · 关联 OPS-05
- [x] T03 登记与顾客想玩 —— 完成标准：S8b-AC-04、05 · 关联 OPS-06
- [x] T04 教学记录与工作记录汇总 —— 完成标准：S8b-AC-06、07；`make api` · 关联 OPS-07
- [x] T05 小程序：S-09 入口、S-11~S-14、S-08 教学完成、C-03 想玩 —— 完成标准：lint、构建通过，手工走通
- [x] T06 后台 M-10、M-09 工作量、M-02 登记、M-06 流失原因；冒烟；文档；推送 —— 完成标准：CI 全绿

## 计划外改动

- `ops/service/tickets.py` 的 `_publish` 改名为 `publish`，交接班转工单时复用。
- 后端 uvicorn 加 `--timeout-graceful-shutdown`（Makefile `dev-backend` 3 秒、镜像 5 秒）：有 SSE 长连接时热重载和停止会一直等。
- `plt.signal` 去掉了从未发布的 `EXCEPTION_DISMISSED`（手工关闭也发 `EXCEPTION_RESOLVED`），events.md 同步。
- 新增小程序公共组件 `components/TitlePicker`（教学完成、快速登记选作品）。
- 登记汇总放在后台 M-02「运营分析」页（原为空页），S9 再加其他分析。
- 删除登记接口 `DELETE /ops/registrations/{kind}/{id}` 不要求幂等键（重复删返回 404，无副作用）。
- 后台 M-02 表格分页补 `total`，否则显示"共 0 条"。
