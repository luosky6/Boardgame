# S27d 门店助手：店长工作台 — 任务（tasks）

> 更新：2026-12-22 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 进度：规格已冻结，页面设计已选定（方案 B + 可开关的右侧面板）；方案自审通过，开始实现。
- 已定决定：单进程后台协程 + 进程内事件；工作台消息表叫 `agt_entry`（`agt_message` 已被 S27a 占用）。
- 踩过的坑：无。
- 未提交改动：无。
- 阻塞：无。

## 任务清单

- [ ] T01 迁移 0058：agt_session、agt_entry、agt_file、agt_job，agt_turn / agt_card 加 session_id；权限点 `agt.workbench`；设置项 wb_*
- [ ] T02 循环拆出 run_loop（限制、事件回调、停止标记）；适配层流式输出（模拟、DeepSeek）
- [ ] T03 会话接口、占用窗口、一轮的后台协程、SSE、停止；数字核对 —— AC-01、02、03、07、10、11
- [ ] T04 工作台工具：读设置 / 改设置卡片、价格草稿、预约和异常列表、审计、指派 / 完成工单、关闭异常、页面入口；确认时的改动检查 —— AC-04、05、06、12
- [ ] T05 文件上传、下载、删除；保留期清理
- [ ] T06 后台任务框架和示例任务"月度经营小结"；重启恢复、失败重试 —— AC-08、09
- [ ] T07 `make api`；后台 `/admin/agent` 页面：会话栏、对话、步骤、流式、面板、卡片、任务、文件、费用；顶栏入口
- [ ] T08 前端单元测试；浏览器核对
- [ ] T09 真实模型小测（硬上限 0.2 元）
- [ ] T10 `make lint`、`make test`、`make weapp`；erd、modules、permissions、store-assistant、CHANGELOG、SPEC 路线；compose 加卷

## 计划外改动
