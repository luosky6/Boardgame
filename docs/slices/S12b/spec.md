# S12b 租借 — 规格（spec）

> 状态：**已实现 v1（自审通过，待用户复核）** · 更新：2026-12-07
> 需求 ID：GAM-13（租出登记、租期、到期提醒、归还验收、逾期）、TXN-11（租金、押金、逾期费、损坏赔偿；押金单独记账、不计入收入）、OPS-09（租借逾期异常） · 覆盖 AC：AC-20、AC-09（已租出的库存不能登记在桌）
> 依赖切片：S3（库存）、S5a/S5c（订单、线下收款、退款）、S6（配件清单、维修档案）、S7a（押金订单）、S8a（异常中心、通知） · 规则来源：[core-flow.md](../../domain/core-flow.md) §5（◐ / ？：本切片的费用和条件全部做成配置，默认不收费），[state-machines.md](../../domain/state-machines.md) §4、§10、§11
> 原 S12 拆成 S12a 等位（已撤销）和本切片。

## 1. 目标

- 店员在店员端把一盒桌游租给一位顾客（扫顾客身份码 + 选这盒库存 + 租期），这盒变为"已租出"，店内不可用。
- 配置了押金时先收押金（订单码或线下收款），付清后才算租出生效；押金单独记账，不算收入，归还后原路全额退回。
- 到期前提醒顾客；过期后进入异常中心（RENTAL_OVERDUE），并提醒顾客。
- 归还时店员对照配件清单验收：完好 → 直接上架；缺件或损坏 → 送修（自动开维修记录）。按配置计算租金、逾期费，店员可填损坏赔偿；有费用时生成一张待付订单（欠款，付清前不能预约、拼团、绑定玩家）。
- 店员可以延期；长期不还可以登记丢失（没收押金，库存退役）。
- 顾客在"我的"里看到自己的租借：哪盒、到期时间、押金和费用状态。

## 2. 非目标

- 顾客自助租借（扫码就租走）：硬性规则 7，租出必须由店员登记。
- 按作品设置"可否租出"、按作品设置不同租金：默认所有在架的库存都可以租，金额全店一个（open-questions）。
- 押金抵扣费用（费用单独付，押金全额退）；部分没收押金。
- 后台的租借列表（店长在店员端看；收入在后台日报里）。

## 3. 状态（state-machines §11 细化）

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | PENDING 待付押金 | 店员登记租出，押金 > 0 | `RENTAL_CREATED` |
| — | ACTIVE 租借中 | 店员登记租出，押金 = 0 | `RENTAL_CREATED` + `RENTAL_STARTED` |
| PENDING | ACTIVE | 押金订单付清（`ORDER_PAID`） | `RENTAL_STARTED` |
| PENDING | CANCELLED 已取消 | 店员取消（填原因）；押金订单过期没付（定时任务） | `RENTAL_CANCELLED` |
| ACTIVE | OVERDUE 已逾期 | 到期时刻已过（定时任务） | `RENTAL_OVERDUE` |
| ACTIVE / OVERDUE | ACTIVE | 店员延期（新的到期时刻在未来） | `RENTAL_EXTENDED` |
| ACTIVE / OVERDUE | RETURNED 已归还 | 店员验收归还 | `RENTAL_RETURNED` |
| ACTIVE / OVERDUE | LOST 已丢失 | 店员登记丢失（填原因，`gam.catalog.manage`） | `RENTAL_LOST` |

- 一盒库存同时只有一条未结束（PENDING / ACTIVE / OVERDUE）的租借（部分唯一索引）。
- 库存状态（state-machines §4 新增 RENTED 已租出）：登记租出时 ON_SHELF → RENTED；取消 → ON_SHELF；归还完好 → ON_SHELF，缺件 / 损坏 → MAINTENANCE（自动开维修记录）；丢失 → RETIRED。RENTED 的库存不能登记在桌、不能送检送修（AC-09）。
- 异常 RENTAL_OVERDUE：OVERDUE 时打开；归还、丢失、延期时自动关闭。

## 4. 行为

### 4.1 租出（GAM-13）

- 前提：`enabled`；库存 ON_SHELF；顾客由身份码识别（必须是已登录的顾客）；顾客没有欠款（`GAM_RENTAL_DEBT`）；顾客未结束的租借 < `max_active_per_user`（默认 2，`GAM_RENTAL_TOO_MANY`）。
- 租期 1 ~ `max_days` 天（默认 3，最多 14）。到期时刻 = 登记时刻 + 天数 × 24 小时（押金付清晚于登记时，从付清时刻重新算）。
- 押金 = `deposit_fen`（默认 0）。> 0 时经 TXN 生成押金订单（来源 `RENTAL_DEPOSIT`，付款人 = 顾客），返回订单码；付清后 ACTIVE。押金订单过期（默认 5 分钟报价有效期）没付 → 定时任务取消租借、库存回到在架。
- 店员可写备注（≤ 64 字，不写个人资料）。

### 4.2 到期提醒与逾期

- 定时任务 `gam.rental.sweep`（每 5 分钟）：
  - ACTIVE 且到期时刻在 `remind_hours` 小时内（默认 24）、还没提醒过 → 通知顾客 `RENTAL_DUE_SOON`（记 reminded_at，只提醒一次）。
  - ACTIVE 且到期时刻已过 → OVERDUE，打开异常 RENTAL_OVERDUE，通知顾客 `RENTAL_OVERDUE`。
  - PENDING 且押金订单已过期没付 → CANCELLED。

### 4.3 延期

- 店员把到期时刻改为"现在之后"的某一天（总租期不超过 `max_days` 天，从租出生效算起）；OVERDUE 回到 ACTIVE，关闭逾期异常，重新允许提醒一次。写审计。

### 4.4 归还验收（GAM-13、TXN-11）

- 店员打开这条租借（或扫这盒的标签），看到配件清单（S6），选择验收结果：`OK` 完好 / `MISSING` 缺件 / `DAMAGED` 损坏；缺件、损坏要写说明（≤ 200 字），可填损坏赔偿（分，≥ 0）。
- 费用（全部按配置，默认 0）：
  - 租金 = `rent_fen_per_day` × 租借天数（生效到归还，按 24 小时向上取整，至少 1 天）；
  - 逾期费 = `overdue_fen_per_day` × 逾期天数（到期到归还，按 24 小时向上取整；没逾期为 0）；
  - 损坏赔偿 = 店员填写。
  - 合计 > 0 → TXN 生成费用订单（来源 `RENTAL_FEE`，行类型 `RENTAL`，算经营收入），状态"待付欠款"（OUTSTANDING）：顾客当场付（订单码或店员登记线下收款），付清前视为欠款。
- 押金：经 TXN 原路全额退回（系统操作）。
- 库存：OK → ON_SHELF；MISSING / DAMAGED → MAINTENANCE（维修记录写说明）。
- 归还前预览：接口先返回费用试算，店员确认后提交。

### 4.5 丢失

- ACTIVE / OVERDUE 且一直没还：店长（`gam.catalog.manage`）登记丢失，填原因，可填赔偿金额（生成费用订单，同上）。押金没收（计入收入"押金没收"），库存退役（RETIRED），关闭逾期异常。

### 4.6 查看

- 店员端 S-15 租借管理（新页面，从"更多"和库存页 S-06 进入）：未结束的租借（逾期的在前），最近归还的；每条：桌游名与库存编号、顾客会员编号、租出时间、到期时间（逾期标红）、押金状态、操作（收押金码、取消、延期、归还验收、丢失）。S-06 库存页在架时显示"租出"，已租出时显示"归还验收"。
- 顾客端 C-11 "我的" → "我的租借"（C-17，新页面）：未结束的和最近 90 天的；到期时间、押金状态（待付时可去支付）、费用订单（待付时可去支付）。
- C-03 桌游详情的在店状态把 RENTED 显示为"已租出"（不可用）。

### 4.7 设置（plt 配置 `gam.rental`，M-06 新分页"租借"）

| 键 | 默认 | 说明 |
|---|---|---|
| `enabled` | true | 是否允许租出 |
| `max_active_per_user` | 2 | 每位顾客同时未结束的租借 |
| `default_days` / `max_days` | 3 / 14 | 默认租期、最长租期（天） |
| `deposit_fen` | 0 | 每盒押金（分），0 = 不收 |
| `rent_fen_per_day` | 0 | 每天租金（分），0 = 免费 |
| `overdue_fen_per_day` | 0 | 逾期每天（分），0 = 不收 |
| `remind_hours` | 24 | 到期前多少小时提醒（0 = 不提醒） |

## 5. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET / PUT | `/gam/rental-settings` | 登录 / `plt.config.manage` | 设置 |
| POST | `/gam/rentals` | `gam.rental` | 租出 `{copy_id, identity_code, days, note}` |
| GET | `/gam/rentals?view=open\|recent` | `gam.rental` | 店员列表 |
| GET | `/gam/rentals/{id}` | `gam.rental` 或本人 | 详情（含配件清单、押金与费用状态） |
| POST | `/gam/rentals/{id}/cancel` · `/extend` · `/return-quote` · `/return` · `/lost` | `gam.rental`（丢失要 `gam.catalog.manage`） | 取消、延期、归还试算、归还、丢失 |
| GET | `/gam/me/rentals` | 登录 | 我的租借 |

写接口都要幂等键。状态不对 409 `GAM_RENTAL_STATE`；库存不在架 409 `GAM_COPY_NOT_RENTABLE`。

## 6. 数据

- `gam.rental`：store_id, copy_id(FK), user_id, status, days, note, deposit_fen, deposit_order_id, rented_at, started_at, due_at, reminded_at, returned_at, condition(OK/MISSING/DAMAGED), condition_note, rent_fen, overdue_fen, damage_fen, fee_order_id, cancel_reason, created_by, returned_by, status_at, version。部分唯一 (copy_id) WHERE 未结束；索引 (user_id, status)、(store_id, status, due_at)。
- `gam.game_copy` 状态加 RENTED。
- TXN：订单来源加 `RENTAL_DEPOSIT`（押金，不算收入；没收后计入"押金没收"）、`RENTAL_FEE`（经营收入）；订单行类型加 `RENTAL`；日报加 `rental_fen`（租借费用收入）。
- OPS：异常类型加 RENTAL_OVERDUE（关联 rental）。
- IAM：权限点 `gam.rental`（租出、归还、延期、取消；店员默认有），数据迁移给已有的预设"店员"角色加上。
- 迁移 0031（GAM 表 + 库存状态）、0032（TXN 来源与行类型 CHECK）、0033（OPS 异常类型）、0034（IAM 店员角色权限）。

## 7. 验收用例

| ID | 用例 | 期望 | AC |
|---|---|---|---|
| S12b-AC-01 | 不收押金租出；库存变 RENTED；同一盒再租、登记在桌、送修 | ACTIVE；409 `GAM_COPY_NOT_RENTABLE`、`GAM_COPY_NOT_PLACEABLE`、`GAM_STATUS_TRANSITION` | AC-20、AC-09 |
| S12b-AC-02 | 顾客有欠款、超过同时租借数、租期越界、关闭租借 | 拒绝 | AC-20 |
| S12b-AC-03 | 收押金：PENDING → 付清 → ACTIVE（到期从付清算起）；押金订单过期未付 → CANCELLED，库存回到在架；店员取消 PENDING | 正确；押金收款不计入经营收入 | AC-20 |
| S12b-AC-04 | 到期提醒只发一次；到期后 OVERDUE、打开 RENTAL_OVERDUE 异常并通知顾客；延期后回到 ACTIVE、异常关闭 | 正确 | AC-20 |
| S12b-AC-05 | 归还完好、未逾期、费用全 0 | RETURNED，库存在架，不生成订单，押金全额退回 | AC-20 |
| S12b-AC-06 | 配置租金和逾期费，逾期 2 天后缺件归还并填赔偿 | 费用 = 租金 + 逾期费 + 赔偿，生成待付费用订单（顾客变为有欠款）；库存送修并有维修记录；异常关闭；日报租借收入在付清后计入 | AC-20 |
| S12b-AC-07 | 登记丢失（店员无权限 403；不填原因 400） | LOST，押金没收计入收入，库存退役，异常关闭 | AC-20 |
| S12b-AC-08 | 顾客"我的租借"只看到自己的；别人的详情 403；并发租同一盒 | 正确；只有一个成功 | AC-20 |

## 8. 隐私与审计

- 店员端只显示顾客会员编号和昵称，不显示手机号；备注提示不要写联系方式。通知只记模板和人数。
- 租出、取消、延期、归还、丢失都写审计；押金退还、没收由系统通过 TXN 执行并留订单记录。
