# S4 营业会话核心 — 技术方案（plan）

> 状态：**已审核 v2**（2026-12-06 第一版已审核；同日按 core-flow v2 整体改写，用户审核通过） · 更新：2026-12-06
> 对应规格：[spec.md](spec.md)（已冻结 v2）

## 1. 涉及模块

| 模块 | 改动内容 | 对外新增的接口 / 事件 |
|---|---|---|
| SES（新） | 桌位会话、玩家、玩家时间线；入桌登记（含锁桌）、访客编号、绑定 / 解绑 / 调换、备注、移除、修正开始时间、换桌 / 合桌 / 拆桌、自动释放；桌况与会话查询 | `ses.service`：`get_open_session(table_id)`、`get_session(id)`、`get_active_seat(user_id)`、`is_user_at_table(user_id, table_session_id)`、`list_active_seats(table_session_id)`（modules.md 已列）；事件见 §4 |
| STR | 桌位加 `short_name`（简称，可空，≤8，同店唯一），迁移 rev 0006；`TableOut` 和创建 / 修改桌位接口带上它；后台桌位表单加"简称"；公开接口 `business_day_start(at)`（已在第一版 T01 加入）；SES 注册停用检查（`register_maintenance_check`，S2 已预留） | 只读 + 钩子 |
| IAM | 不改。SES 调用已有的 `identify_by_code`（会员码 → 用户）、`get_user_brief`（昵称）；SES 注册注销检查：绑定了计费中玩家的用户不能注销 | 钩子 |
| core | `core/permissions.py`：删除 `ses.payer.change`；`ses.seat.join_on_behalf` → `ses.seat.bind`；新增 `ses.checkout.write_off`（店长）。已有角色预设同步 | — |

依赖方向：SES → STR、SES → IAM，与 modules.md 一致。STR、IAM 不 import SES，检查函数由 SES 注册进去。

## 2. 数据库

迁移 `20261206_ses_init.py`（rev 0005）**原地重写**（第一版尚未推送）：本地先 `alembic downgrade 0004`，删掉旧文件，`make migration module=ses name=init` 重新生成，再改回 rev `0005`、补 `CREATE SCHEMA` / `DROP SCHEMA`。字段按 erd.md §3。

| 表 | 要点 |
|---|---|
| `table_session` | `store_id`、`table_id`（只存 ID，不建跨模块外键）、`status`(OPEN/RELEASED)、`locked_at`、`locked_by`、`released_at`、`release_reason`(ALL_CLOSED/MOVED_OUT)、`version`。部分唯一索引 `(table_id) WHERE status='OPEN'`（AC-01）；CHECK：RELEASED 时 `released_at`、`release_reason` 不为空。第一版的 `initial_seat_count`、`payer_user_id` 删除 |
| `seat` | 玩家。`store_id`、`table_session_id`、`seq_no`（本会话内的登记顺序，移入的玩家接着编）、`business_day`（date）、`label`、`note`（≤20，可空）、`status`(ACTIVE/REMOVED；S5 加 QUOTED/CLOSED/CLOSED_WITH_DEBT/WRITTEN_OFF)、`started_at`、`added_by`、`user_id`（可空 = 访客）、`bound_at`、`billing_end_at`、`closed_at`、`close_type`、`version`。部分唯一索引 `(user_id) WHERE status='ACTIVE' AND user_id IS NOT NULL`（R5，S5 把 QUOTED 加进条件）；唯一 `(table_session_id, seq_no)`；唯一 `(store_id, business_day, label)`（R35）；CHECK：`user_id` 与 `bound_at` 同时为空或同时不空；索引 `(table_session_id, status)`。第一版的 `origin`、`claimed_at`、`payer_user_id`、EMPTY 状态删除 |
| `seat_event` | `seat_id`、`table_session_id`、`type`(ADDED/BOUND/UNBOUND/NOTE_CHANGED/REMOVED/MOVED_IN/MOVED_OUT/START_CORRECTED)、`actor_type`、`actor_id`、`payload` jsonb、`occurred_at`。只追加，索引 `(seat_id, occurred_at)` |

**访客编号的生成**：前缀 = 桌位 `short_name`，为空时用 `code` 去掉数字部分的前导零（正则 `^([A-Za-z]+)0*(\d+)$` → `\1\2`，不匹配就原样使用）。在已锁住的会话事务里查询 `max(label 的流水号) WHERE store_id=? AND business_day=? AND label LIKE '<前缀>-%'`，加 1。同一张桌同一时间只有一个 OPEN 会话，而所有登记都先锁住该会话行，所以同一桌的编号生成是串行的；唯一约束兜底，万一冲突返回 409 让店员重试。

**并发做法**：

- 锁桌（给空闲桌登记、移到空闲桌）：直接插入会话，靠部分唯一索引兜底，`IntegrityError` → 409 `SES_TABLE_OCCUPIED`。
- 同一会话上的写操作先 `SELECT … FOR UPDATE` 锁住 `table_session` 行，把对同一桌的操作串行化（两人同时绑定同一个访客时，后到的看到已绑定，返回 409 `SES_SEAT_TAKEN`）。
- 同一用户在两桌并发绑定：锁的是不同会话，由 `seat` 上的部分唯一索引兜底 → 409 `SES_ALREADY_SEATED`；事前先查一次，以便正常情况下返回带桌号的提示。
- 调换绑定：先把两个玩家的 `user_id` 都置空并 flush，再交叉写回，避免中间状态撞上部分唯一索引。
- 移动涉及多个会话：按 `table_session.id` 排序后依次加锁，避免死锁；目标桌空闲时新建会话，同样靠唯一索引兜底。
- 约束名 → 错误码的映射沿用第一版的 `flush_or_conflict`。

## 3. API

前缀 `/api/v1/ses`。写接口都带 `Idempotency-Key`（S4-AC-13）。所有响应带 `server_time`（spec §4.9）。

| 方法 | 路径 | 调用方 | 权限 | 说明 |
|---|---|---|---|---|
| GET | `/board` | 店员 | 在职员工 | 可视化桌况（S-01）：每张桌（STR `list_tables`）+ OPEN 会话摘要 + 计费中的玩家（ID、编号、备注、昵称、`started_at`、`bound_at`、`added_at`）。一次返回全部桌，定时刷新用 |
| POST | `/tables/{table_id}/players` | 店员 | `ses.seat.add`；桌位空闲时还需 `ses.table.lock` | 入桌登记 `{count, identity_codes?: []}`：空闲桌先锁桌；生成 `count` 个玩家；`identity_codes` 依次绑定到新玩家（个数 ≤ count）。返回会话详情 + `over_capacity` |
| GET | `/sessions/{id}` | 店员 | 在职员工 | 会话详情（S-03）：桌位、全部玩家（含已移除的，带昵称和用户编号）、玩家时间线 |
| POST | `/seats/{id}/bind` | 店员 | `ses.seat.bind` | `{identity_code}` |
| POST | `/seats/{id}/unbind` | 店员 | `ses.seat.bind` | `{reason}`；审计 |
| POST | `/seats/swap-binding` | 店员 | `ses.seat.bind` | `{seat_a, seat_b, reason}`；同一会话、至少一个已绑定；审计 |
| PUT | `/seats/{id}/note` | 店员 | 在职员工 | `{note}`（空串 = 清除） |
| POST | `/seats/remove` | 店员 | `ses.seat.remove` | `{seat_ids, reason}`；审计；可能触发释放 |
| POST | `/seats/correct-start` | 店员 | `ses.seat.correct_start` | `{seat_ids, started_at, reason}`：只改 ACTIVE；`business_day_start(now) ≤ started_at ≤ now`，否则 400 `SES_START_OUT_OF_RANGE`；审计 |
| POST | `/seats/move` | 店员 | `ses.seats.move`；目标空闲时还需 `ses.table.lock` | `{seat_ids, target_table_id}`：目标有 OPEN 会话就并入，空闲就自动锁桌；全部来自目标桌 400；目标停用 409；返回 `over_capacity` |
| GET | `/tables/{token}` | 任何人（可不登录） | 公开 | C-05：桌位公开信息（STR `resolve_tag`）+ `occupied`；登录时再带 `my_seat`（若已绑定本桌）和 `visitors`（本桌未绑定玩家的 ID、编号、`started_at`）。失效令牌 410 |
| POST | `/tables/{token}/bind` | 已登录用户 | 登录 | 顾客绑定 `{seat_id}`：校验令牌 → 桌位 → OPEN 会话 → 玩家属于本会话、ACTIVE、未绑定 → 用户没有其他计费中玩家 → 绑定（by=USER） |
| GET | `/me/current` | 已登录用户 | 登录 | C-06 / C-01：我绑定的计费中玩家（没有返回 `null`）：桌号、编号、`started_at`。不含同桌其他人 |

- 只凭 `seat_id`、不带桌位令牌的顾客绑定接口不存在。
- 错误码：`SES_TABLE_OCCUPIED`、`SES_TABLE_NOT_LOCKED`、`SES_TABLE_IN_MAINTENANCE`、`SES_ALREADY_SEATED`（details 带桌号）、`SES_SEAT_TAKEN`、`SES_SEAT_NOT_FOUND`、`SES_SEAT_NOT_ACTIVE`、`SES_SEAT_NOT_BOUND`、`SES_START_OUT_OF_RANGE`、`SES_MOVE_SAME_TABLE`、`SES_LABEL_CONFLICT`；令牌问题沿用 STR 的 404 / 410，会员码问题沿用 IAM。

## 4. 事件

payload 按 events.md SES 节，只放 ID 和时间，不放昵称、手机号、备注；`source_type` 按 spec Q2。

| 事件 | 触发 | source_type |
|---|---|---|
| `TABLE_LOCKED` | 给空闲桌登记；移到空闲桌时自动锁桌 | SYSTEM_FACT |
| `SEAT_ADDED` | 给已锁定的桌入桌登记（一次一条，含全部 seat_ids）；锁桌那次不发，玩家已在 `TABLE_LOCKED.seat_ids` 中（state-machines §2） | SYSTEM_FACT |
| `SEAT_BOUND` | 店员绑定（by=STAFF）、顾客绑定（by=USER）；调换时为新绑定发 | SYSTEM_FACT |
| `SEAT_UNBOUND` | 解除绑定；调换时为原绑定发 | SYSTEM_FACT |
| `SEAT_REMOVED` | 移除（每个玩家一条） | SYSTEM_FACT |
| `SEAT_START_CORRECTED` | 修正开始时间（一次一条，含全部 seat_ids） | STAFF_REPORTED |
| `SEATS_MOVED` | 换桌 / 合桌 / 拆桌（按原会话各一条） | SYSTEM_FACT |
| `TABLE_RELEASED` | 最后一个玩家结束或被移走 | SYSTEM_FACT |

备注不发事件（只是店员端的辨认辅助）。本切片没有订阅者（GAM、PLT、RSV 的订阅在 S6~S8）。释放判断写成 SES 内部函数 `_release_if_empty(table_session)`，S5 结账关闭玩家时复用。

## 5. 前端

| 终端 | 页面 / 组件 | 说明 |
|---|---|---|
| 小程序 | S-01 可视化桌况 | 网格桌卡（spec §4.7）：玩家标记（昵称 / 编号 + 备注；颜色深浅按开始时间；长按 / 悬浮显示开始时间和时长）；【+1】快捷登记；点标记多选 → 底部操作条（换桌、绑定、移除、修正时间）；**拖动**：用 Taro 的 touch 事件自己实现（长按标记后跟手移动，松手时按坐标命中桌卡），H5 下同时支持鼠标；**点选兜底**：选中后点"换桌"，再点目标桌卡；"新"标记；10 秒刷新；停用 / 恢复保留 |
| 小程序 | S-02 入桌登记 | 桌位（从 S-01 带入或选择）→ 人数步进器 → 可选"扫会员码绑定"（可扫多次，显示已扫的昵称）→ 确认；超容量时提示"已超出容量（可加椅子）" |
| 小程序 | S-03 会话详情 | 玩家列表（编号、昵称、备注、开始时间、已计时长、绑定方式）；每个玩家的 ⋯ 菜单：绑定 / 解除绑定 / 调换、备注、修正开始时间、移除；整桌：再登记、修正全部开始时间、换桌；时间线折叠显示；10 秒刷新 |
| 小程序 | S-04 换桌确认 | 弹层：列出要移动的玩家和目标桌（空闲 / 占用、移入后人数，超容量提示）→ 确认 |
| 小程序 | C-05 桌位页 | 改用 `/ses/tables/{token}`：未锁定 → "请联系店员"；已锁定未登录 → "已开台" + "绑定我的计时"（去登录再回来）；已登录 → 访客列表（"T1-03 · 10:02 开始"）→ 选一个 → "就是我" 确认；已绑定本桌 → 直接进 C-06 |
| 小程序 | C-06 游玩中心（基础版） | 桌号、我的编号、开始时间、已计时长（每秒走字，用 `server_time` 校正）、"结账请到前台" |
| 小程序 | C-01 首页 | 有当前玩家时显示"游玩中心"卡片（桌号 + 已计时长），点进 C-06 |
| 小程序 | 计时组件 | `components/Elapsed`：输入 `started_at` 与时钟偏差，显示 时:分（C-06 带秒）；另导出按开始时间算颜色深浅的工具函数 |
| 后台 | 桌位管理 | 桌位表单加"简称"一栏（选填），列表显示简称；其他操作店长用小程序店员端（后台桌况在后续切片） |

页面与路由按 IA；S-02、S-03、C-06 是新页面，S-04 是 S-01 / S-03 内的弹层；加入 `routes.ts` 和 `app.config.ts` 的店员 / 顾客分包。

## 6. 适配层

| 能力 | 做法 |
|---|---|
| 扫顾客会员码 | 已有 `scan.scan()`；拿到码值文本后原样提交给 SES，由后端解析。扫码不直接绑定（硬性规则 7）：扫完先弹确认框"确认绑定到 T1-03？"，店员点确认后才提交。确认框不预先显示昵称，因为会员码一次性，预先解析就会把它用掉 |
| 拖动 | 只用 Taro 的 `onTouchStart/Move/End` 与 `createSelectorQuery` 取桌卡位置；后者属于平台能力，放进 `adapters/` 的 `layout.measure()`，H5 用 `getBoundingClientRect` 实现 |
| 定时刷新 | 用 `useDidShow` / `useDidHide` 启停 `setInterval`，不涉及平台接口 |
| 本机"新"标记 | `storage` 适配层，键 `ses.seen.<session_id>` |

## 7. 测试策略

| 验收用例 | 测试方式 |
|---|---|
| S4-AC-01 | pytest：两个独立连接并发给同一张空闲桌登记（`asyncio.gather`），只有一个成功；数据库只有一个 OPEN 会话、2 个玩家 |
| S4-AC-02 | pytest：未锁定桌顾客绑定 409 `SES_TABLE_NOT_LOCKED`；`/tables/{token}` 未登录时不含访客列表 |
| S4-AC-03、04 | pytest：冻结时钟；T009 10:00 登记 4 → 3 人按编号绑定 → 10:30 再登记 1 并绑定；断言开始时间、编号 `T9-01~05`、绑定前后 `started_at` 不变；4 人桌再登记 2 人返回 `over_capacity` |
| S4-AC-05 | pytest：登记时带会员码绑定；之后店员绑定；`SEAT_BOUND.by=STAFF` |
| S4-AC-06 | pytest：已绑定 T001 再绑 T002 409（顺序 + 并发）；两顾客并发绑定同一访客 |
| S4-AC-07 | pytest：解绑后 ACTIVE、`user_id` 为空、`started_at` 不变；调换（一方为访客、双方都已绑定两种）；无原因 400；审计、`seat_event`、事件各一组 |
| S4-AC-08 | pytest：移除后 REMOVED；再登记的编号不复用被移除的 |
| S4-AC-09 | pytest：整桌修正；晚于现在、早于营业日开始 400；无原因 400 |
| S4-AC-10 | pytest：拆桌到空闲桌（自动锁桌）→ 合回；开始时间、绑定、编号不变；移空的会话 RELEASED(MOVED_OUT) |
| S4-AC-11 | pytest：移除最后一个玩家 → RELEASED(ALL_CLOSED) + `TABLE_RELEASED`；同营业日再登记，编号接着流水号；跨营业日从 01 开始 |
| S4-AC-12 | 时钟前进 3 小时后查询，状态和开始时间不变 |
| S4-AC-13 | 每个写接口同一幂等键提交两次，玩家数、事件数、审计数不变 |
| S4-AC-14 | 路由遍历测试：SES 员工接口都声明权限；顾客调用 403；`/me/current` 只含自己的玩家 |
| 停用钩子 | 有 OPEN 会话时停用桌位 409 `STR_TABLE_IN_USE`；释放后可以停用 |
| 注销钩子 | 绑定了计费中玩家的用户注销被拒绝 |
| 端到端 | Playwright 冒烟：店员登记 2 人 → 顾客扫码按编号绑定 → C-06 显示计时 → 店员在 S-01 把一个玩家拖到空闲桌 → 移除两人 → 两张桌都空闲 |
| 前端 | node test：计时格式化、时钟偏差校正、颜色深浅函数、拖动命中计算 |

## 8. 风险与备选

| 风险 | 备选 |
|---|---|
| 小程序里拖动体验不稳定（滚动与拖动冲突、命中不准） | 长按 300ms 才进入拖动，避免与滚动冲突；点选兜底始终可用，拖动只是快捷方式 |
| 10 秒轮询的负载 | `/board` 一次返回全部桌（三条 SQL），8 张桌、几台设备可忽略；S8 换推送 |
| 手机时钟不准导致时长显示偏差 | 用 `server_time` 算偏差；费用只在后端算（S5） |
| 移动时多桌并发操作死锁 | 按 ID 顺序加锁；仍发生时数据库报错回滚，返回 409 让店员重试 |
| 部分唯一索引条件在 S5 要扩展（加 QUOTED） | S5 迁移重建该索引；在 erd 中注明 |
| `seat_event` 和 outbox 事件内容重复 | 有意保留：`seat_event` 是玩家时间线（业务查询用），outbox 是对外发布；两者同一事务写入 |
| 访客编号用 `LIKE` 查流水号 | 每桌每天几十条，有 `(store_id, business_day, label)` 唯一索引可用前缀扫描；不值得单独建计数表 |

## 9. 规格中未写、由本方案确定的技术细节（请审核）

- **登记与锁桌合并成一个接口** `POST /tables/{table_id}/players`：前端不用区分"锁桌"和"加人"；权限按桌位是否空闲分别检查。
- **登记时带会员码**：`identity_codes` 按顺序绑定到新生成的玩家；任何一个码无效，整次登记失败（不留下一半）。
- **调换绑定**限同一桌位会话里两个计费中的玩家（state-machines §2）；跨桌绑错时先解除绑定，再重新绑定。
- **移入的玩家**保留 seat_id，只改 `table_session_id`，`seq_no` 在目标会话接着编；`seat_event` 记 MOVED_OUT / MOVED_IN 以及两边的会话 ID。
- **一次移动**可以包含来自多张桌的玩家，按原会话分别发 `SEATS_MOVED`、分别判断是否移空。
- **C-05 未登录可看**桌位状态；访客列表和绑定需要登录（spec Q5）。
- **扫会员码后的确认框**不预先解析会员码（会员码一次性，解析即消耗），只确认"绑定到哪个玩家"。
- **IAM 注销检查**：绑定了计费中玩家的用户不能注销。
- **后台只改桌位表单**（简称）；其余店长通过小程序店员端操作。
- **简称不能与其他桌的前缀撞车**：STR 保存简称时，检查它不等于同店其他桌的简称或"去前导零后的编号"（否则 409 `STR_SHORT_NAME_TAKEN`）；访客编号的唯一约束再兜底。
- **改简称不影响已有编号**：编号在登记时生成并保存，之后改简称只影响新登记的玩家。
