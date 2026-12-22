# S27b 门店助手：待确认卡片 — 任务（tasks）

> 更新：2026-12-22 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 进度：规格自审通过、待用户复核；按自助推进模式开始实现。
- 已定决定：执行在客户端、走原接口，幂等键 = 卡片编号，审计靠请求编号 `agtcard-<编号>`。
- 踩过的坑：无。
- 未提交改动：无。
- 阻塞：无。

## 任务清单

- [ ] T01 迁移 0057：`agt_card`，`agt_turn.cards`；设置 `card_minutes`、`turn_cards` —— 完成标准：迁移能执行、能回滚
- [ ] T02 六个提议工具和系统提示 —— 完成标准：AC-01、06、10、11 通过
- [ ] T03 确认、取消、上报接口，运行记录加卡片数 —— 完成标准：AC-02~05、07~09、12 通过；`make api`
- [ ] T04 小程序：CONFIRM 卡片、执行表、预约页预填、`CallOptions` 幂等键和请求编号 —— 完成标准：单元测试通过，浏览器核对在桌顾客叫店员、店员归位
- [ ] T05 真实模型小测（硬上限 0.1 元）
- [ ] T06 冒烟、`make lint`、`make test`、`make weapp`
- [ ] T07 文档：erd、modules、store-assistant（如有补充）、CHANGELOG、SPEC 路线状态、open-questions

## 计划外改动
