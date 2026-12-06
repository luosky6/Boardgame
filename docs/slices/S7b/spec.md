# S7b 拼团 — 规格（spec）

> 状态：**已冻结 v1（自审通过，待用户复核）** · 更新：2026-12-06
> 需求 ID：RSV-05（发起）、RSV-06（加入 / 退出，满员与重复加入）、RSV-07（组局大厅）、RSV-08（微信分享）、RSV-09（成团提醒、订阅消息；不含拼团审核） · 覆盖 AC：AC-14（拼团部分）、AC-27（拼团部分）
> 依赖切片：S7a（RSV 模块、到店关联注册口） · 规则来源：[state-machines.md](../../domain/state-machines.md) §8，[billing-rules.md](../../domain/billing-rules.md) §6，[privacy.md](../../domain/privacy.md)，[information-architecture.md](../../ui/information-architecture.md) C-10、S-02、S-10

## 1. 目标

- 顾客在 C-10"拼团"分页浏览组局大厅（按日期、桌游、新手友好、是否还有空位筛选），发起拼团（指定桌游或开放式、时间、时长、最少 / 最多人数、经验要求、新手友好、一句话介绍）。
- 其他顾客加入、退出；不超员、不重复加入（AC-14）。有欠款不能发起或加入（AC-27）。
- 人数达到最少人数自动成团，通知全体成员（成团提醒）；截止时间仍不足最少人数自动取消并通知。
- 通过分享链接（小程序转发 / H5 复制链接）邀请朋友打开拼团详情。
- 成团的拼团到店时，店员在 S-02 登记时关联它 → 已到店（COMPLETED）。店员在 S-10 查看当天拼团、取消拼团。

## 2. 非目标

- 拼团审核（发起人审批加入申请）：MVP 之后。
- 成员带同伴（一个成员只代表自己一人）；拼团预留桌位（需要时由店员另建预约）。
- 站内通知中心、店员消息中心（S8，PLT-02）；本切片只做通知适配层（订阅消息，模拟实现记录发送）。

## 3. 状态（state-machines §8，本切片校准）

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | OPEN | 发起（发起人自动成为第一个成员） | `PARTY_CREATED` |
| OPEN | CONFIRMED | 成员数达到最少人数（自动） | `PARTY_JOINED` + `PARTY_CONFIRMED` |
| CONFIRMED | OPEN | 有人退出后低于最少人数 | `PARTY_LEFT` + `PARTY_UNCONFIRMED` |
| OPEN / CONFIRMED | CANCELLED | 发起人取消；店员 `rsv.manage` 取消（填原因）；截止时仍 OPEN 自动取消 | `PARTY_CANCELLED` |
| CONFIRMED | COMPLETED | 入桌登记时关联（只限今天的拼团） | `PARTY_ARRIVED` |

- **满员不是单独的状态**：成员数 = 最多人数时显示"已满"，不能再加入；有人退出后又可加入。
- 截止时间 = 开始前 `party_deadline_minutes`（默认 120）分钟；截止后不能加入、退出，只能由发起人或店员取消。

## 4. 行为

### 4.1 发起（RSV-05）

- 开始时间、时长校验同预约（营业时间内、最多提前 `max_days_ahead` 天、时长范围），且开始时间晚于"现在 + 截止提前量"。
- 人数：`2 ≤ min_size ≤ max_size ≤ party_max_size`（默认 12）。
- 桌游：可选一个上架作品（`title_id`），不选为开放式。
- 经验要求 `experience`：`ANY` 不限 / `PLAYED` 玩过 / `EXPERT` 熟练；`beginner_friendly` 新手友好；`intro` 一句话介绍 ≤ 64 字（公开显示，提示不要写联系方式）。
- 每人同时发起的有效（OPEN / CONFIRMED）拼团不超过 `party_max_active_per_user`（默认 2）；有欠款拒绝 `RSV_DEBT_OUTSTANDING`。

### 4.2 加入、退出（RSV-06）

- 加入：拼团 OPEN / CONFIRMED、未过截止时间、成员数 < 最多人数、本人未加入（行锁 + 部分唯一索引）；有欠款拒绝。成员数达到最少人数且 OPEN → CONFIRMED。错误：`RSV_PARTY_FULL`、`RSV_PARTY_ALREADY_JOINED`、`RSV_PARTY_CLOSED`。
- 退出：成员本人、截止前；发起人不能退出（只能取消）。退出后低于最少人数且 CONFIRMED → 回到 OPEN。
- 已退出的成员可以再次加入。

### 4.3 组局大厅（RSV-07）

- 列出开始时间在未来的 OPEN / CONFIRMED 拼团，按开始时间排序；筛选：营业日、桌游、新手友好、只看有空位。
- 卡片：时间、时长、桌游（或"开放式"）、人数（已加入 / 最少~最多）、经验要求、新手友好、发起人昵称。
- 详情：以上 + 介绍 + 成员昵称（隐私：只显示昵称，没填显示"玩家"）；本人是否已加入；可加入 / 退出 / 取消 / 分享。
- "我的拼团"：本人发起或加入的（有效的 + 最近 30 天）。

### 4.4 分享（RSV-08）

- 详情页"分享"：小程序走平台转发（适配层，标题 = 拼团摘要，路径 = 详情页）；H5 复制详情链接。分享链接只打开详情页，不自动加入（硬性规则 7 的同类原则）。

### 4.5 提醒（RSV-09）

- 后端通知适配层 `plt.service.notify.send(user_ids, template, data)`：模拟实现只记录"模板 + 人数"到日志（不含个人资料），真实实现（微信订阅消息）由接手方补。
- 成团（`PARTY_CONFIRMED`）通知全体成员；取消（`PARTY_CANCELLED`）通知除操作人外的成员。由 RSV 订阅事件发送。
- 小程序在发起、加入时经适配层请求订阅授权（模拟实现直接同意）。

### 4.6 到店（S-02）

- S-02 "关联今天的预约"列表同时列出今天已成团的拼团；登记时带 `party_id` → 同一事务里 COMPLETED，发 `PARTY_ARRIVED`。不能关联 → 409 `RSV_NOT_ARRIVABLE`。一次登记只能关联一条预约或一个拼团。

### 4.7 店员（S-10）

- S-10 增加"拼团"分页：某营业日的拼团（含已取消、已到店），可取消（填原因）。

### 4.8 设置（`rsv.settings` 增加字段）

| 键 | 默认 | 说明 |
|---|---|---|
| `party_max_size` | 12 | 拼团最多人数上限 |
| `party_max_active_per_user` | 2 | 每人同时发起的有效拼团 |
| `party_deadline_minutes` | 120 | 开始前多久截止加入 |

## 5. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/rsv/parties` | 登录 | 发起 |
| GET | `/rsv/parties` | 登录 | 大厅（`day`、`title_id`、`beginner_friendly`、`has_spots`） |
| GET | `/rsv/parties/{id}` | 登录 | 详情 |
| GET | `/rsv/me/parties` | 登录 | 我的拼团 |
| POST | `/rsv/parties/{id}/join` · `/leave` · `/cancel` | 登录（取消：发起人或 `rsv.manage`） | 加入、退出、取消 |
| GET | `/rsv/staff/parties?day=` | `rsv.manage` | 某营业日的拼团 |
| GET | `/rsv/arrivals` | `ses.seat.add` | 返回值增加今天已成团的拼团 |
| — | SES `POST /ses/tables/{id}/players` | — | body 增加 `party_id` |

## 6. 数据

- `rsv.party`：store_id, organizer_user_id, title_id, start_at, end_at, min_size, max_size, experience, beginner_friendly, intro, deadline_at, status, member_count, cancel_reason, cancelled_by, arrived_table_session_id, status_at, created_at, version。CHECK 2 ≤ min ≤ max；0 ≤ member_count ≤ max_size。
- `rsv.party_member`：party_id, user_id, status(JOINED/LEFT), joined_at, left_at；唯一 (party_id, user_id) WHERE JOINED。
- 迁移 0018 `rsv_party`。

## 7. 验收用例

| ID | 用例 | 期望 |
|---|---|---|
| S7b-AC-01 | 发起：参数越界、条数上限、有欠款 | 拒绝；正常发起后发起人是成员、OPEN |
| S7b-AC-02 | 加入到最少人数 | CONFIRMED，成员收到成团提醒 |
| S7b-AC-03 | 重复加入；满员后加入；并发加入最后一个位置 | 409；只有一人成功，成员数不超 |
| S7b-AC-04 | 退出使人数低于最少；发起人退出；截止后加入 / 退出 | 回到 OPEN；拒绝；拒绝 |
| S7b-AC-05 | 截止时仍不足最少人数 | 自动 CANCELLED，成员收到通知 |
| S7b-AC-06 | 大厅筛选；详情只显示昵称 | 正确 |
| S7b-AC-07 | 关联今天已成团的拼团登记；关联未成团 / 已取消的 | COMPLETED；409 |
| S7b-AC-08 | 非发起人取消；店员取消不填原因；有欠款加入 | 403；400；409 |

## 8. 隐私与审计

- 拼团页面只显示成员昵称（privacy.md）；不显示会员编号、手机号。介绍文字提示不要写联系方式。
- 店员取消写审计；顾客操作只发事件。通知日志只记模板和人数。
