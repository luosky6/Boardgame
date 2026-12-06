# S8b 清单、交接班与登记 — 规格（spec）

> 状态：**已冻结 v1（按 2026-12-06 用户拍板编写，自审通过，待用户复核）** · 更新：2026-12-06
> 需求 ID：OPS-05（每日待办、交接班、开店和闭店检查）、OPS-06（未满足需求、流失原因登记）、OPS-07（教学管理、员工工作记录） · 覆盖 AC：AC-15（交接班部分）
> 依赖切片：S8a（工单、异常、站内通知） · 规则来源：[operations-rules.md](../../domain/operations-rules.md) §3~§5，[information-architecture.md](../../ui/information-architecture.md) C-03、S-09、S-11~S-13、M-09、M-10

## 1. 目标

- 店长在后台（M-10 模板）维护开店、闭店、日常检查清单；店员在 S-11 逐项勾选、写备注，按营业日记录。
- 交接班（S-12）：交班人看系统汇总（未完成工单、打开中的异常、今天没勾完的清单项）→ 写备注 → 交班；另一位店员"确认接班"，交班人手上处理中的工单转给接班人。不排班、不打卡。
- 快速登记（S-13）：未满足需求（满桌被拒、想玩的桌游没有）、流失原因；顾客在 C-03 桌游详情没有在架库存时点"想玩"，自动记一条未满足需求。
- 教学：教学工单完成时可以记桌游和人数，时长 = 完成 − 领取；不收费。
- 员工工作记录：按员工汇总工单（完成数、平均处理时长）、教学（次数、人数、时长）、清单勾选数；店员看自己的（S-09"我的工作记录"），店长在 M-09 看全部。没有手工工时。

## 2. 非目标

- 排班、打卡、考勤、工时（operations-rules §3）。
- 想玩清单与有货提醒（GAM-12，S10）；本切片的"想玩"只记未满足需求。
- 工单模板（M-10 只做检查清单模板）。
- 登记类数据的分析报表（S9 / DAT）；本切片只提供列表和按类别计数。
- 维修登记：已有 S-06 维修记录（S6），S-13 只放"去库存详情"的入口。

## 3. 检查清单（OPS-05）

- 模板 `checklist_template`：名称、类别（OPEN 开店 / CLOSE 闭店 / DAILY 日常）、条目（有序，每条 `key` + 文字 ≤60 字）、启用、排序。`ops.checklist.template` 维护；条目 `key` 编辑时保持不变，新增条目生成新 key。
- 执行 `checklist_run`：(模板, 营业日) 唯一；店员第一次勾选时创建，**把模板条目文字快照进来**，当天改模板不影响已开始的执行。
- 条目执行 `checklist_run_item`：(run, key) 唯一；done、备注（≤100 字，不写个人资料）、勾选人、勾选时间。可以取消勾选（同一营业日内）。重复提交同一状态幂等。
- 今天视图：每个启用模板一张卡：条目、是否勾选、勾选人、备注；进度 n/m。已停用但今天已开始执行的模板也显示。
- 权限：查看与勾选 `ops.checklist.run`。

## 4. 交接班（OPS-05）

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | PENDING | 交班人提交（`ops.checklist.run`） | `HANDOVER_CREATED` |
| PENDING | ACKNOWLEDGED | 另一位店员确认接班 | `HANDOVER_ACKNOWLEDGED` |
| PENDING | CANCELLED | 交班人撤回 | `HANDOVER_CANCELLED` |

- 汇总（提交时快照进 `summary`）：打开中的工单（待领取 + 处理中，带负责人）、打开中的异常、今天启用模板里没勾的清单项。提交前可先预览汇总。
- 交班备注 ≤200 字。全店同时只有一条 PENDING（部分唯一索引）；已有时再提交返回 409 `OPS_HANDOVER_PENDING`。
- 接班人不能是交班人（409 `OPS_HANDOVER_SELF`）。确认时：交班人负责的处理中工单负责人改为接班人（发 `TICKET_CLAIMED`，by = HANDOVER）。
- 提交后给全体店员发站内通知"交班：等待接班"；确认后通知交班人"已接班"。
- 列表：当前 PENDING（S-12 顶部）、最近 7 天的交接记录。

## 5. 登记（OPS-06）

- 未满足需求 `unmet_demand`：
  - 类型 TABLE_FULL（满桌被拒，人数 1~50）/ GAME_UNAVAILABLE（想玩的桌游没有，作品必填）/ OTHER（备注必填）。
  - 来源 STAFF（S-13，`ops.register`）/ USER（顾客 C-03 点"想玩"）。
  - 顾客"想玩"：作品必须上架、当前**没有在架库存**（有在架库存时 409 `OPS_GAME_AVAILABLE`，页面上不显示按钮）；同一顾客同一作品同一营业日只记一条（重复返回已有，`existing=true`）；不需要在桌。
  - 字段：营业日、发生时间、备注（≤100 字）、登记店员 / 顾客 user_id（顾客来源，只用于去重，不在列表里显示）。
- 流失原因 `churn_record`：原因（`ops.settings.churn_reasons` 里的一项，默认：价格偏高、环境或座位、桌游不够、等待太久、服务、距离交通、其他）、备注（≤100 字）、登记店员、营业日。**不关联顾客**（只由店员登记，匿名汇总）。
- 店员登记后 10 分钟内可以删除自己的登记（录错），之后不能改。
- 列表：S-13 今天的登记；后台按日期区间列表 + 按类型 / 作品 / 原因计数（M-09 不放，放 M-02 运营分析"登记"分页，`dat.report.view`）。

## 6. 教学与工作记录（OPS-07）

- 教学工单（TEACH、RULES）完成时可以带 `title_id`（上架作品）和 `players`（1~50），都可空；记在工单上。不收费。
- 工作记录（只读汇总，不建表）：时间区间（营业日，最长 31 天）内每位员工：
  - 完成工单数（按类型）、平均处理分钟（完成 − 领取，只算有领取时间的）；
  - 教学次数、教学人数合计、教学分钟合计，以及教过的作品前 5；
  - 清单勾选条数；交班 / 接班次数。
- 店员看自己的：`GET /ops/me/work`；店长看全部：`GET /ops/work`（`iam.staff.manage`）。

## 7. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/ops/checklists/today` | `ops.checklist.run` | 今天的清单视图 |
| POST | `/ops/checklists/{template_id}/items/{key}` | `ops.checklist.run` | 勾选 / 取消（done、note） |
| GET / POST | `/ops/checklist-templates` | `ops.checklist.template` | 模板列表 / 新建 |
| PUT | `/ops/checklist-templates/{id}` | `ops.checklist.template` | 修改（含启用 / 停用） |
| GET | `/ops/handovers/preview` | `ops.checklist.run` | 交班汇总预览 |
| GET / POST | `/ops/handovers` | `ops.checklist.run` | 当前与最近 7 天 / 提交交班 |
| POST | `/ops/handovers/{id}/acknowledge` · `/cancel` | `ops.checklist.run` | 接班 / 撤回 |
| GET / POST | `/ops/registrations?day=` | `ops.register` | 今天（或某日）的登记 / 新建（kind=UNMET \| CHURN） |
| DELETE | `/ops/registrations/{kind}/{id}` | `ops.register` | 10 分钟内删除自己的 |
| GET | `/ops/registrations/summary?from=&to=` | `dat.report.view` | 区间列表与计数 |
| POST | `/ops/me/wants` | 登录 | 顾客"想玩"（title_id） |
| POST | `/ops/tickets/{id}/complete` | `ops.ticket.handle` | 增加可选 body：title_id、players（教学类） |
| GET | `/ops/me/work?from=&to=` · `/ops/work?from=&to=` | 店员 · `iam.staff.manage` | 工作记录 |

## 8. 数据

- 迁移 0021 `ops_s8b`：`ops.checklist_template`、`ops.checklist_run`、`ops.checklist_run_item`、`ops.shift_handover`、`ops.unmet_demand`、`ops.churn_record`；`ops.service_ticket` 加 `teach_title_id`、`teach_players`。
- 配置 `ops.settings` 加 `churn_reasons`（字符串列表，1~20 项，每项 ≤20 字）。
- 种子：三张演示模板（开店、闭店、日常）。

## 9. 界面

- C-03 桌游详情：没有在架库存时显示"想玩（现在没有）"，点后提示"已记下，有货后再来看看"。
- S-09：入口每日检查（显示今日进度）、交接班（有待接班时标"待接班"）、快速登记、我的工作记录。
- S-11 每日检查；S-12 交接班；S-13 快速登记；S-14 我的工作记录（近 7 天 / 30 天切换）。
- S-08：完成教学、规则讲解工单时弹出"教了哪款、几个人"（可跳过）。
- 后台：M-10 模板（检查清单模板）；M-09 员工加"工作量"分页；M-02 运营分析加"登记"分页；M-06 运营分页加流失原因选项。

## 10. 验收用例

| ID | 用例 | 期望 |
|---|---|---|
| S8b-AC-01 | 店员勾选开店清单一条；同时另一店员勾同一条；取消勾选；当天改模板文字 | 执行只建一次；勾选幂等；已开始的执行显示旧文字 |
| S8b-AC-02 | 交班预览含打开中工单、异常、未勾清单项；提交；再提交；本人接班 | 快照正确；409 `OPS_HANDOVER_PENDING`；409 `OPS_HANDOVER_SELF` |
| S8b-AC-03 | 另一店员接班 | 交班人处理中的工单转给接班人；通知交班人；状态 ACKNOWLEDGED |
| S8b-AC-04 | 店员登记满桌被拒、想玩没有、流失原因；10 分钟内删除；11 分钟后删除；删别人的 | 成功；成功；409；403 |
| S8b-AC-05 | 顾客对没有在架库存的作品点想玩两次；对有在架库存的作品点想玩 | 一条（第二次 existing）；409 `OPS_GAME_AVAILABLE` |
| S8b-AC-06 | 完成教学工单带作品和人数；工作记录汇总 | 教学次数、人数、分钟、作品正确；完成数与平均处理时长正确 |
| S8b-AC-07 | 顾客调用店员接口；店员看全员工作记录 | 403；403（无 `iam.staff.manage`） |
