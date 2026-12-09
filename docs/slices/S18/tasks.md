# S18 积分与徽章 — 任务（tasks）

> 更新：2026-12-09 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 规格、方案（用户 2026-12-08 决定范围）
- [x] T02 迁移、模型、配置、权限点 —— 完成标准：迁移可审查
- [x] T03 积分账本、获得、退款收回、过期 —— 完成标准：S18-AC-01~05
- [x] T04 兑换与核销 —— 完成标准：S18-AC-06
- [x] T05 徽章 —— 完成标准：S18-AC-07
- [x] T06 接口、权限、注销 —— 完成标准：S18-AC-08、09
- [x] T07 后台：积分与徽章规则、兑换项、用户积分
- [x] T08 顾客端 C-21 / C-22、我的入口、邀请；店员端核销
- [x] T09 文档（erd、events、permissions、privacy、SPEC、CHANGELOG、open-questions）、lint、测试

## 计划外改动

- 店员端核销页编号为 S-17（`staff/S17Redeem`），放在「更多」宫格里，需要 `mbr.points.redeem`。
- 小程序适配层 `share` 增加 `url(path)`，给邀请二维码用（H5 返回完整链接，小程序返回页面路径，见 open-questions 157）。
- 预置徽章补成 8 个（规格原文列了 7 个，见 open-questions 158）。
- 新增徽章素材库 `packages/badge-art`（用户 2026-12-09 要求）：徽章定义加可选的 `icon`（素材名），小程序 `components/BadgeMedal`，后台徽章弹窗加图案选择；C-22 按 UI 审核意见改版（总览、机制名、已获得样式、计数、进度条尺寸、排序）。
