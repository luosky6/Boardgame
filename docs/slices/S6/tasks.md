# S6 在桌、归位与游玩中心 — 任务（tasks）

> 更新：2026-12-06 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 迁移与模型：库存新状态、在桌记录、配件清单、维修记录 —— 完成标准：迁移可升降 · 关联 GAM-05/08
- [x] T02 登记在桌、改桌、归位、释放转待归位、整桌随移；SES `lock_open_session` 与 `moved_to_table_id` —— 完成标准：S6-AC-01~09、12 通过 · 关联 GAM-05/06、SES-12
- [x] T03 配件清单与维修档案；状态机补全 —— 完成标准：S6-AC-10、11 通过；`make api` · 关联 GAM-08
- [x] T04 小程序：C-03 登记、C-06 在桌桌游、S-03 / S-05 / S-06 —— 完成标准：lint、构建通过，手工走通 · 关联 SES-11
- [x] T05 后台 M-05：配件清单、维修记录、在桌历史 —— 完成标准：lint、构建通过，手工走通
- [x] T06 冒烟、文档（erd、events、modules、state-machines、open-questions、SPEC 路线）；推送 —— 完成标准：CI 全绿

## 计划外改动

- 维修记录结束原因：在桌送修时在桌记录的结束原因新增 `MAINTENANCE`（erd 原来只列了 MOVED / RESHELVED / TABLE_RELEASED / CORRECTED）。
- `table_placement` 加 `store_id`，方便按门店列出在桌记录。
- 位置历史排序加 ID 作为第二排序键（同一时刻的两条记录顺序稳定）。
- 状态接口的入参改为只接受可手动设置的状态（`ManualStatus`），在桌、待归位只能经登记和释放产生。
- C-03 登记扩展得到兼容提示时留在页内显示提示和"去游玩中心"，不只是弹 toast。
- 冒烟测试加 GitHub 注解报告器（`tests/smoke/gh-reporter.mjs`）：失败用例和原因出现在公开的 check-run 注解里，不登录也能排查 CI。
