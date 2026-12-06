# S6 在桌、归位与游玩中心 — 规格（spec）

> 状态：**已冻结 v1（自审通过，待用户复核）** · 更新：2026-12-06
> 需求 ID：GAM-05（在桌登记）、GAM-06（归位）、GAM-08（配件清单、维修档案）、SES-11（游玩中心）、SES-12（分级授权） · 覆盖 AC：AC-09、AC-10、AC-12
> 依赖切片：S3（库存、标签）、S4（桌位会话、玩家绑定） · 规则来源：[core-flow.md](../../domain/core-flow.md) R20、R25~R30，[state-machines.md](../../domain/state-machines.md) §4，[permissions.md](../../domain/permissions.md) GAM 一节，[information-architecture.md](../../ui/information-architecture.md) C-03、C-06、S-05、S-06

## 1. 目标

- 店里正在玩的桌游能在系统里看到"在几号桌"：店员在 S-06 / 桌位详情里登记，顾客扫盒子码在 C-03 点"登记到我的桌"。登记错了可以改桌（R27）。
- 桌位释放（全员结账、换桌移空）时还在桌上的桌游**不阻塞释放**，自动变为**待归位**；店员在 S-05"待归位"页签看到待办，逐个或批量归位（R20、R30）。整桌换桌时桌游随桌移动。
- 同一盒库存同时只在一处：在架、在某桌、待归位、检查中、维修中（R26）。扩展登记到没有基础版的桌只提示、不拒绝（AC-09）。
- 每盒库存有**配件清单**和**维修档案**（GAM-08）：送修时自动开一条维修记录，修好上架时自动结束；店长可补记费用和说明。
- 顾客游玩中心 C-06 增加"本桌在桌桌游"，可扫盒子登记；只显示自己的计时和本桌桌游，不显示同桌其他人（SES-11/12、AC-10）。

## 2. 非目标

- RFID 自动识别在桌（IOT 轨道；本切片的 `place` 已留 `placed_by_type=RFID`）。
- 店员待办 / 工单系统（S8 OPS 订阅 `GAME_TO_RESHELVE` 生成归位工单）；本切片的"待办"就是 S-05 的待归位列表和数量提示。
- 呼叫服务（S8）；想玩清单提醒、顾客端在店状态的细化（GAM-12，S10）；门店地图上显示桌游名（STR-05，S10）。
- 租借（S12）。AC-09 中"已租出的库存被登记在桌"在 S12 补测试；本切片的规则已拒绝 ON_SHELF / ON_TABLE / TO_RESHELVE 以外的所有状态。

## 3. 角色与入口

| 角色 | 终端 | 能做的操作 |
|---|---|---|
| 顾客 | C-03（扫盒子码打开） | 在计时中时显示"登记到我的桌"：把这盒登记到自己玩家所在的桌（从架上、待归位或别的桌拿来） |
| 顾客 | C-06 游玩中心 | 看本桌在桌桌游；"扫盒子登记"打开扫码（只打开 C-03） |
| 店员 | S-03 桌位详情 | 本桌在桌桌游；归位；"登记桌游"（搜索库存选择） |
| 店员 | S-05 桌游 | 新增"在桌""待归位"页签；待归位页签显示数量、可多选批量归位 |
| 店员 | S-06 库存详情 | 登记在桌 / 改桌（选桌）、归位；配件清单、维修记录（只读）、位置历史显示桌号 |
| 店长 | 后台 M-05 库存详情 | 同店员的状态操作；编辑配件清单；新增、编辑、结束维修记录 |

## 4. 行为

### 4.1 登记在桌（GAM-05，R25~R29）

- 前置：目标桌有 OPEN 桌位会话；库存状态是 ON_SHELF、TO_RESHELVE 或 ON_TABLE。其余状态（检查中、维修中、退役，以及 S12 的租出）拒绝 `GAM_COPY_NOT_PLACEABLE`。
- 权限：店员需要 `gam.placement.manage`，可登记到任何开台的桌；顾客只能登记到**自己绑定的计费中玩家所在的桌**，否则 403 `GAM_NOT_AT_TABLE`。
- 已在目标桌：幂等返回，不重复记录。
- 从 ON_SHELF / TO_RESHELVE：新建在桌记录，状态 → ON_TABLE，发 `GAME_PLACED`（带 `from_status`）。
- 从别的桌（ON_TABLE）：结束旧记录（`MOVED`；请求带 `correct=true` 时为 `CORRECTED`），新建一条，发 `GAME_MOVED`。
- 扩展兼容：库存是扩展作品，且目标桌上（包括这次登记后）没有它的基础作品的库存、也没有它的版本"需要 / 兼容"的版本的库存时，返回 `warnings`，**不拒绝**（AC-09）。
- 位置历史：结束当前位置记录，写一条 `TABLE` 位置。
- 并发：登记时锁住目标桌的 OPEN 会话（SES 公开接口），与桌位释放互斥；同一盒的并发登记由库存行锁和"每盒只有一条未结束在桌记录"的部分唯一索引保证。

### 4.2 桌位释放 → 待归位（GAM-06，R20，AC-12）

- GAM 订阅 `TABLE_RELEASED`：该桌位会话上未结束的在桌记录全部结束（`TABLE_RELEASED`），库存 → TO_RESHELVE，每盒发 `GAME_TO_RESHELVE`。位置历史保持在该桌（实物还在桌上）。
- **整桌换桌**：换桌把来源桌的玩家全部移走、来源会话因此释放时，`TABLE_RELEASED` 带 `moved_to_table_id`；目标桌仍开台时桌游随桌移动（结束 `MOVED`，新记录挂到目标会话，发 `GAME_MOVED`），否则转待归位。部分玩家换桌时桌游不动（默认值，见 open-questions）。
- 订阅者幂等：只处理仍挂在该会话上的未结束记录。

### 4.3 归位（R30）

- 只有店员 `gam.reshelve`。可批量：每盒从 ON_TABLE / TO_RESHELVE → ON_SHELF；已在架的跳过；其他状态整批拒绝。
- ON_TABLE 的结束在桌记录（`RESHELVED`）。位置历史回到归属货架层（没有归属层则只结束当前位置）。每盒发 `GAME_RESHELVED`。

### 4.4 状态变更与在桌

- 状态机按 state-machines §4 补全：ON_TABLE → MAINTENANCE（游玩中损坏，结束在桌记录 `MAINTENANCE`）；TO_RESHELVE → INSPECTION。
- 改归属货架层时，若库存在桌或待归位，只改归属，不动当前位置记录。

### 4.5 配件清单与维修档案（GAM-08）

- 配件清单：每盒一份，`items` 为 `[{name, qty}]`（最多 100 项），乐观锁 `version`；店长 `gam.catalog.manage` 编辑，店员只读。
- 维修记录：`kind`（REPAIR 修补 / PARTS 补配件 / CLEAN 清洁 / OTHER 其他）、说明、费用（分，可空）、开始与结束时间。
  - 送修（→ MAINTENANCE）时自动开一条（kind=REPAIR，说明取送修备注）；离开 MAINTENANCE（上架或退役）时自动结束所有未结束的记录。
  - 店员 `gam.copy.status` 可新增记录、编辑说明和费用、结束记录（例如记录"补了 2 张卡"而不送修）。
  - 记录只追加和编辑，不删除；每次写审计。

### 4.6 查询

- 库存列表 / 详情增加 `table_id`、`table_code`（在桌时为当前桌，待归位时为最后所在的桌）；位置历史显示桌号。
- `GET /gam/placements`（店员）：当前所有在桌记录，可按 `table_id` 过滤，用于 S-03 和桌况。
- `GET /gam/me/placements`（顾客）：我计费中玩家所在桌的在桌桌游；不在计时返回空列表。只返回作品名、版本、编号、登记时间，**不返回登记人**。
- 库存详情增加 `placements`（在桌历史，最近 20 条）、`manifest`、`maintenance`。

## 5. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/gam/copies/{id}/place` | 登录；店员 `gam.placement.manage` 或顾客本人在该桌 | body `{table_id?, correct?}`；顾客不传 table_id 时取自己所在桌；返回 `{copy, warnings}` |
| POST | `/gam/copies/reshelve` | `gam.reshelve` | body `{copy_ids}`；返回已归位数量 |
| GET | `/gam/placements` | `gam.placement.manage` | `?table_id=` |
| GET | `/gam/me/placements` | 登录 | 本人所在桌 |
| GET | `/gam/copies/to-reshelve/count` | `gam.reshelve` | 待归位数量（S-05 提示） |
| PUT | `/gam/copies/{id}/manifest` | `gam.catalog.manage` | body `{items, version}` |
| POST | `/gam/copies/{id}/maintenance` | `gam.copy.status` | 新增维修记录 |
| PATCH | `/gam/maintenance/{id}` | `gam.copy.status` | 改说明、费用；`close=true` 结束 |

## 6. 数据

- `game_copy.status` 增加 ON_TABLE、TO_RESHELVE。
- 新表 `gam.table_placement`（见 erd §4）：end_reason 增加 MAINTENANCE；部分唯一索引 `(copy_id) WHERE ended_at IS NULL`；索引 `(table_session_id) WHERE ended_at IS NULL`。
- 新表 `gam.component_manifest`（copy_id 主键，items jsonb，version，updated_at）与 `gam.maintenance_record`（id，copy_id，kind，description，cost_fen，opened_at，closed_at，opened_by，closed_by）。
- `asset_location_history.location_type` 增加 `TABLE`。

## 7. 事件

`GAME_PLACED`、`GAME_MOVED`、`GAME_TO_RESHELVE`、`GAME_RESHELVED`（payload 见 events.md）；`TABLE_RELEASED` payload 增加可选 `moved_to_table_id`。

## 8. 验收用例

| ID | 用例 | 期望 |
|---|---|---|
| S6-AC-01 | 店员把在架库存登记到开台的桌 | ON_TABLE，有一条在桌记录和 TABLE 位置，发 `GAME_PLACED` |
| S6-AC-02 | 登记到未开台的桌；登记检查中 / 维修中的库存 | 拒绝 |
| S6-AC-03 | 同一盒并发登记到两张桌 | 只有一条未结束的在桌记录；第二次为改桌（MOVED），不会两桌同时在桌（AC-09） |
| S6-AC-04 | 扩展登记到没有基础版的桌；再登记基础版后登记另一扩展 | 第一次成功并带提示；第二次无提示（AC-09） |
| S6-AC-05 | 顾客登记到自己所在的桌；登记到别的桌；不在计时时登记 | 第一个成功；后两个 403 |
| S6-AC-06 | 全员结账、桌位释放时桌上还有桌游 | 桌位照常释放；桌游 → TO_RESHELVE，发 `GAME_TO_RESHELVE`；待归位数量 +1（AC-12） |
| S6-AC-07 | 待归位的桌游被另一桌登记 | → ON_TABLE，`from_status=TO_RESHELVE`（R29） |
| S6-AC-08 | 店员批量归位（在桌 + 待归位）；顾客调用归位 | 前者全部 ON_SHELF、位置回到归属层；后者 403（R30） |
| S6-AC-09 | 整桌换桌；部分玩家换桌 | 整桌时桌游随桌到新桌；部分时桌游不动 |
| S6-AC-10 | 在桌的库存送修；修好上架 | 在桌记录结束，自动开维修记录；上架时记录自动结束 |
| S6-AC-11 | 编辑配件清单版本冲突；店员编辑配件清单 | 409；403 |
| S6-AC-12 | 顾客看 `/gam/me/placements`；看 `/gam/placements` | 只有本桌桌游、无登记人；403（AC-10） |

## 9. 隐私与审计

- 顾客接口不返回登记人、同桌玩家；在桌记录的 `placed_by_id` 只给店员接口。
- 店员登记 / 改桌 / 归位、配件清单、维修记录写审计；顾客登记只发事件（来源 USER_REPORTED）。
