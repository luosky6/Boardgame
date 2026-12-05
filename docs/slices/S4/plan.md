# S4 营业会话核心 — 技术方案（plan）

> 状态：**已审核**（2026-12-06，用户确认；同日按座位模型修订 §2、§3、§5、§9） · 更新：2026-12-06
> 对应规格：[spec.md](spec.md)（已冻结）

## 1. 涉及模块

| 模块 | 改动内容 | 对外新增的接口 / 事件 |
|---|---|---|
| SES（新） | 桌位会话、席位、席位时间线；锁桌、入桌、加席位、代入桌、移除、修正开始时间、改付款人、换桌 / 合桌 / 拆桌、自动释放；桌况与会话查询 | `ses.service`：`get_open_session(table_id)`、`get_session(id)`、`get_active_seat(user_id)`、`is_user_at_table(user_id, table_session_id)`、`list_active_seats(table_session_id)`（modules.md 已列）；事件见 §4 |
| STR | 公开接口补 `business_day_start(at)`（营业日开始时刻，UTC，用于修正开始时间的下限）；SES 在启动时注册停用检查（`register_maintenance_check`，S2 已预留） | 只读 + 钩子 |
| IAM | 不改。SES 调用已有的 `identify_by_code`（身份码 → 用户）、`get_user_brief`（昵称）；SES 注册注销检查（`register_deletion_check`）：有计费中的席位时不能注销账号 | 钩子 |
| core | 权限点不变（`ses.*` 已在 `core/permissions.py`） | — |

依赖方向：SES → STR、SES → IAM，与 modules.md 一致。STR、IAM 不 import SES，检查函数由 SES 注册进去。

## 2. 数据库

迁移 `20261206_ses_init.py`（rev 0005），新建 schema `ses`；`app/registry.py` 加入 `ses`。字段按 erd.md §3。

| 表 | 要点 |
|---|---|
| `table_session` | `store_id`、`table_id`（只存 ID，不建跨模块外键）、`status`(OPEN/RELEASED)、`locked_at`、`locked_by`、`initial_seat_count`、`payer_user_id`（可空）、`released_at`、`release_reason`(ALL_CLOSED/MOVED_OUT)、`version`。部分唯一索引 `(table_id) WHERE status='OPEN'`（AC-01）；CHECK：RELEASED 时 `released_at`、`release_reason` 不为空 |
| `seat` | 座位。`store_id`、`table_session_id`、`seq_no`（座位号：锁桌时 1…容量，加座位接着编号）、`origin`(LOCK/ADDED/JOIN，空座为空)、`status`(EMPTY/ACTIVE/REMOVED；S5 加 QUOTED/CLOSED/CLOSED_WITH_DEBT)、`user_id`（可空 = 同行人）、`claimed_at`、`started_at`（空座为空）、`payer_user_id`、`billing_end_at`、`closed_at`、`close_type`、`version`。部分唯一索引 `(user_id) WHERE status='ACTIVE' AND user_id IS NOT NULL`（R5，S5 把 QUOTED 加进条件）；唯一 `(table_session_id, seq_no) WHERE status <> 'REMOVED'`；CHECK：EMPTY ⇔ `origin`、`started_at` 为空且未绑定；索引 `(table_session_id, status)` |
| `seat_event` | `seat_id`、`table_session_id`、`type`(CLAIMED/UNCLAIMED/REMOVED/ADDED/MOVED_IN/MOVED_OUT/START_CORRECTED/PAYER_CHANGED)、`actor_type`、`actor_id`、`payload` jsonb、`occurred_at`。只追加，索引 `(seat_id, occurred_at)` |

**并发做法**：

- 锁桌：直接插入，靠部分唯一索引兜底，`IntegrityError` → 409 `SES_TABLE_OCCUPIED`。
- 同一会话上的所有写操作先 `SELECT … FOR UPDATE` 锁住 `table_session` 行，把对同一桌的操作串行化（两人同时绑定同一个座位时，后到的会看到座位已被绑定，返回 409 `SES_SEAT_TAKEN`）。
- 同一用户在两桌并发入桌：锁的是不同会话，由 `seat` 上的部分唯一索引兜底 → 409 `SES_ALREADY_SEATED`；事前也会先查一次，以便正常情况下返回带桌号的友好提示。
- 移桌涉及两个会话：按 `table_session.id` 排序后依次加锁，避免死锁；目标桌空闲时新建会话，同样靠唯一索引兜底（并发时 409，提示刷新）。

## 3. API

前缀 `/api/v1/ses`。写接口都带 `Idempotency-Key`（S4-AC-13）。所有响应带 `server_time`（§4.7 计时校正）。

| 方法 | 路径 | 调用方 | 权限 | 说明 |
|---|---|---|---|---|
| GET | `/board` | 店员 | 在职员工 | 桌况（S-01）：每张桌（来自 STR `list_tables`）+ OPEN 会话摘要（会话 ID、锁桌时间、席位数、已认领数、付款人昵称、最近一次认领时间）。定时刷新用 |
| POST | `/sessions` | 店员 | `ses.table.lock` | 锁桌：`{table_id, seated_count, payer_identity_code?, allow_over_capacity}`：按容量生成座位，前 `seated_count` 个设为已入桌。桌位停用 409；`seated_count` 超过容量且未带 `allow_over_capacity` → 409 `SES_OVER_CAPACITY`（前端二次确认后带上标记重提，新幂等键） |
| GET | `/sessions/{id}` | 店员 | 在职员工 | 会话详情（S-03）：桌位、付款人、全部席位（含已移除的，带用户昵称和用户编号）、席位时间线 |
| POST | `/sessions/{id}/seat-in` | 店员 / 付款人 | `ses.seat.add` 或本桌付款人 | 把空座设为已入桌 `{seat_ids, started_at?}`：`started_at` 只有店员能填，范围 `locked_at ≤ t ≤ now` |
| POST | `/sessions/{id}/seats` | 店员 | `ses.seat.add` | 加空座 `{count, allow_over_capacity}`（座位不够时） |
| POST | `/sessions/{id}/join-on-behalf` | 店员 | `ses.seat.join_on_behalf` | 代入桌 `{seat_id, identity_code}`，规则同顾客入桌 |
| POST | `/seats/{id}/remove` | 店员 | `ses.seat.remove` | `{reason}`：LOCK/ADDED 已绑定 → 解除绑定；JOIN 或未绑定 → REMOVED，座位号在容量以内时补回空座。审计 |
| POST | `/sessions/{id}/correct-start` | 店员 | `ses.seat.correct_start` | `{seat_ids, started_at, reason}`：只改 ACTIVE 席位；`business_day_start(now) ≤ started_at ≤ now`，否则 400 `SES_START_OUT_OF_RANGE`。审计 |
| POST | `/sessions/{id}/payer` | 店员 / 付款人 | `ses.payer.change` 或本桌付款人 | `{user_id}`：新付款人须在本桌有 ACTIVE 席位，否则 409 `SES_PAYER_NOT_SEATED` |
| POST | `/sessions/{id}/move` | 店员 | `ses.seats.move` | `{seat_ids, target_table_id, allow_over_capacity}`：目标有 OPEN 会话就并入，空闲就自动锁桌；目标 = 原桌 400；目标停用 409 |
| GET | `/tables/{token}` | 任何人（可不登录） | 公开 | C-05：桌位公开信息（STR `resolve_tag`）+ `occupied`；登录时再带 `my_seat`（若在本桌）。不返回任何人的信息。失效令牌 410 |
| POST | `/join` | 已登录用户 | 登录 | 入桌 `{table_token, seat_id}`：校验令牌 → 桌位 → OPEN 会话 → 座位属于本会话 → 未在其他桌计费 → 绑定（已入桌：继承开始时间；空座：从现在计时，来源 JOIN）→ 无付款人时成为付款人 |
| GET | `/me/current` | 已登录用户 | 登录 | C-06 / C-01：我当前的席位和会话（没有返回 `null`）：桌号、我的 `started_at`、是否付款人、本桌席位列表（序号、开始时间、是否已认领、是否付款人、已认领者昵称、是否我自己；同行人挂在谁名下） |

- 付款人可做的操作（设为已入桌、改付款人）与店员共用同一接口：有权限点或是本桌当前付款人二者满足其一。路由遍历测试中把它们登记为"员工权限点 + 付款人"。
- 入桌必须带桌位令牌（§4.2），只凭 `table_id` 的入桌接口不存在。
- 错误码：`SES_TABLE_OCCUPIED`、`SES_TABLE_NOT_LOCKED`、`SES_TABLE_IN_MAINTENANCE`、`SES_ALREADY_SEATED`（details 带桌号）、`SES_OVER_CAPACITY`、`SES_SEAT_NOT_ACTIVE`、`SES_PAYER_NOT_SEATED`、`SES_START_OUT_OF_RANGE`、`SES_MOVE_SAME_TABLE`；令牌问题沿用 STR 的 404 / 410。

## 4. 事件

payload 按 events.md SES 节，只放 ID 和时间，不放昵称、手机号；`source_type` 按 spec Q3。

| 事件 | 触发 | source_type |
|---|---|---|
| `TABLE_LOCKED` | 锁桌；移桌到空闲桌时自动锁桌 | SYSTEM_FACT |
| `SEAT_ADDED` | 空座变为已入桌（店员 / 付款人设为已入桌，或顾客绑定空座）；锁桌时设为已入桌的座位不单发，已在 `TABLE_LOCKED.seat_ids` 中；空座本身不发事件 | SYSTEM_FACT |
| `SEAT_CLAIMED` | 入桌、代入桌、锁桌时付款人自动认领 | SYSTEM_FACT |
| `SEAT_UNCLAIMED` / `SEAT_REMOVED` | 移除入桌 | SYSTEM_FACT |
| `SEAT_START_CORRECTED` | 修正开始时间（一次一条，含全部 seat_ids） | STAFF_REPORTED |
| `PAYER_CHANGED` | 改付款人；第一个入桌者自动成为付款人 | SYSTEM_FACT |
| `SEATS_MOVED` | 换桌 / 合桌 / 拆桌 | SYSTEM_FACT |
| `TABLE_RELEASED` | 最后一个席位结束或被移走 | SYSTEM_FACT |

本切片没有订阅者（GAM、PLT、RSV 的订阅在 S6~S8）。释放判断写成 SES 内部函数 `_release_if_empty(table_session)`，S5 的结账关闭席位时复用。

## 5. 前端

| 终端 | 页面 / 组件 | 说明 |
|---|---|---|
| 小程序 | S-01 桌况 | 由 S2 的桌位列表改为桌况列表：每桌显示空闲 / 占用 / 停用、已认领/席位数、最早开始时间；空闲桌点"锁桌"进 S-02，占用桌进 S-03；有新入桌的桌标"新"（本机记录各会话最后查看时间）；页面显示时每 10 秒刷新；停用 / 恢复保留 |
| 小程序 | S-02 锁桌向导 | 选桌（可从 S-01 带入）→ 锁定 → 座位图里点选已到的人坐的座位（可加座位，超容量二次确认）→ 可选扫身份码指定付款人 → 确认 |
| 小程序 | S-03 会话详情 | 席位列表（状态、来源、认领人、开始时间、已计时长）；操作：把空座设为已入桌（可填入桌时间）、加座位、代入桌（选座位后扫身份码）、移除（填原因）、修正开始时间（单个或整桌，填原因）、改付款人、移桌（进 S-04）；10 秒刷新；时间线折叠显示 |
| 小程序 | S-04 换桌 | 勾选席位 → 选目标桌（显示空闲 / 占用）→ 确认 |
| 小程序 | C-05 桌位页 | 改用 `/ses/tables/{token}`：未锁定 → "请联系店员"；已锁定 → 座位列表（已入桌未绑定的显示开始时间、空座、已绑定的不可选）→ 选座 → "确认入桌"（未登录先去登录再回来）；已在本桌 → 直接进 C-06 |
| 小程序 | C-06 游玩中心（基础版） | 桌号、我的已计时长（每秒走字，用 `server_time` 校正）、我是否付款人、同行人 / 同桌列表；付款人可把空座设为已入桌、转让付款人 |
| 小程序 | C-01 首页 | 有当前席位时显示"游玩中心"卡片（桌号 + 已计时长），点进 C-06 |
| 小程序 | 计时组件 | `components/Elapsed`：输入 `started_at` 与时钟偏差，显示 时:分（C-06 带秒） |
| 后台 | — | 本切片无新页面（店长用小程序操作；后台桌况在后续切片） |

页面与路由按 IA；S-02、S-03、S-04、C-06 是新页面，加入 `routes.ts` 和 `app.config.ts` 的店员 / 顾客分包。

## 6. 适配层

| 能力 | 做法 |
|---|---|
| 扫顾客身份码 | 已有 `scan.scan()`（S2 的 IdentityResult 在用）；S-02、S-03 拿到码值文本后原样提交给 SES，由后端解析。扫码本身不触发入桌（硬性规则 7）：扫完先弹确认框（"确认代顾客入桌？"），店员点确认后才提交 |
| 定时刷新 | 用 `useDidShow` / `useDidHide` 启停 `setInterval`，不涉及平台接口 |
| 本机"新"标记 | `storage` 适配层，键 `ses.seen.<session_id>` |

## 7. 测试策略

| 验收用例 | 测试方式 |
|---|---|
| S4-AC-01 | pytest：两个独立连接并发锁同一张桌（`asyncio.gather`），只有一个 201，另一个 409；数据库只有一个 OPEN 会话 |
| S4-AC-02 | pytest：未锁定桌入桌 409 `SES_TABLE_NOT_LOCKED`；`/tables/{token}` 不含人员信息 |
| S4-AC-03、04 | pytest：用可控时钟（`clock` 冻结）6 人桌锁 4 人 → 3 人绑定继承 10:00 → 第 5 人绑定空座 JOIN 从 10:30；原座位不变 |
| S4-AC-05 | pytest：第一个入桌者成为付款人、未认领席位转挂；转让后再转挂 |
| S4-AC-06 | pytest：自助入桌超容量 409 `SES_OVER_CAPACITY`；代入桌不带确认 409、带确认成功 |
| S4-AC-07 | pytest：已在 T001 再入 T002 409（顺序 + 并发两种） |
| S4-AC-08 | pytest：LOCK 席位解除认领（开始时间不变、仍 ACTIVE）；JOIN 席位 REMOVED；审计、`seat_event`、outbox 事件各一条 |
| S4-AC-09 | pytest：整桌修正；晚于现在、早于营业日开始 400；无原因 400 |
| S4-AC-10 | pytest：拆桌到空闲桌（自动锁桌）→ 合回；开始时间、付款人不变；移空的会话 RELEASED(MOVED_OUT) |
| S4-AC-11 | pytest：移除最后一个席位 → RELEASED(ALL_CLOSED) + `TABLE_RELEASED`；之后可再次锁桌 |
| S4-AC-12 | 无需代码：系统没有任何基于时间的状态变化；用一个测试断言"时钟前进 3 小时后查询，状态和开始时间不变" |
| S4-AC-13 | pytest：每个写接口同一幂等键提交两次，席位数、事件数、审计数不变 |
| S4-AC-14 | 沿用路由遍历测试：SES 员工接口都声明权限；顾客调用 403；付款人接口单独测"非付款人顾客 403" |
| 停用钩子 | pytest：有 OPEN 会话时停用桌位 409 `STR_TABLE_IN_USE`；释放后可以停用 |
| 注销钩子 | pytest：计费中的用户注销被拒绝 |
| 端到端 | Playwright 冒烟：店员锁桌 → 顾客扫码入桌 → C-06 显示计时 → 店员移除 → 桌位空闲 |
| 前端 | node test：计时格式化与时钟偏差校正 |

## 8. 风险与备选

| 风险 | 备选 |
|---|---|
| 10 秒轮询在 8 张桌、几台设备下的负载 | `/board` 一次查询返回全部桌（两条 SQL），负载可忽略；S8 换推送 |
| 手机时钟不准导致时长显示偏差 | 用 `server_time` 算偏差；费用只在后端算（S5），显示偏差不影响金额 |
| 移桌时两桌并发操作死锁 | 按 ID 顺序加锁；仍发生时数据库报错回滚，返回 409 让店员重试 |
| 部分唯一索引条件在 S5 要扩展（加 QUOTED） | S5 迁移重建该索引；在 erd 中注明 |
| `seat_event` 和 outbox 事件内容重复 | 有意保留：`seat_event` 是席位时间线（业务查询用），outbox 是对外发布；两者同一事务写入 |

## 9. 规格中未写、由本方案确定的技术细节（请审核）

- **同桌列表显示昵称**：C-06 的同桌列表显示已认领者的昵称（用户自己填的公开资料），不显示手机号、用户编号；转让付款人时需要靠昵称选人。
- **付款人不能加座位**：付款人只能把已有空座设为已入桌（且只能用当前时间）；加座位、超容量只有店员能做。
- **超容量确认**：接口用 `allow_over_capacity` 标记表示"已二次确认"，没带标记时返回 409 `SES_OVER_CAPACITY`，前端弹确认框后重提。
- **锁桌时付款人自动绑定的座位**：1 号座位，计 `SEAT_CLAIMED`。
- **锁桌时已入桌的座位**：取座位号 1…M（店员在座位图里选的是"几个"，座位号只是编号，不对应实际椅子）。
- **移入座位的编号**：优先占用目标会话最小的空座号（该空座行删除，空座没有业务历史），没有空座就接着编号；原会话移出的座位号补回空座。`seat_event` 记录 MOVED_OUT / MOVED_IN 以及原会话。座位行本身不复制，只改 `table_session_id` 和 `seq_no`（保留 seat_id，方便追溯）。
- **移桌到空闲桌**自动锁桌时，`locked_by` = 操作的店员，`locked_at` = 移桌时间，按容量生成座位，`initial_seat_count` = 移入的座位数，`payer_user_id` 取移入席位中第一个已认领的付款人。
- **C-05 未登录可看**：未锁定 / 已锁定的状态不需要登录就能看；点"确认入桌"时才要求登录。
- **IAM 注销检查**：计费中（有 ACTIVE 席位）的用户不能注销账号（S2 预留的钩子）。
- **后台本切片无页面**；店长通过小程序店员端操作。
