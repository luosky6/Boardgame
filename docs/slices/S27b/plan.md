# S27b 门店助手：待确认卡片 — 方案（plan）

> 状态：自审通过 · 更新：2026-12-22 · 规格：[spec.md](spec.md) · 需求 ID：AGT-03

## 1. 总体做法

- **执行在客户端，走原接口。** 后端不代用户调用其他模块的写接口：AGT 只负责生成卡片、核对卡片、记录结果。确认后由小程序用生成好的接口类型调用原接口，权限、校验、幂等、审计都是原接口自己的，满足 store-assistant §4"和手动操作完全一样"。
- **幂等键 = 卡片编号。** 原接口的幂等记录保证一张卡片最多执行一次；重复确认、断网重试都只会拿到第一次的结果。
- **审计标识**：客户端调用原接口时带 `X-Request-ID: agtcard-<卡片编号>`。后端已经接受客户端的请求编号并写进 `plt.audit_log.request_id`，不用改审计表。
- 不加跨模块依赖：提议工具只调用对方**已公开的只读接口**查显示内容（桌号、桌游名、工单），和 S27a 相同。

## 2. 数据（迁移 0057）

`agt.agt_card`

| 字段 | 说明 |
|---|---|
| id | UUIDv7，同时是原接口的幂等键 |
| store_id, turn_id | 所属轮次 |
| subject_key | 所有人（S27a 的身份哈希） |
| action | CALL_STAFF / WISH / OPEN_RESERVE / OPEN_GAME / CLAIM_TICKET / RESHELVE |
| params | jsonb，只有编号和枚举（桌位、工单、盒子、桌游编号，日期时间人数） |
| display | jsonb，卡片上显示的公开内容（桌号、桌游名、等待分钟） |
| status | PROPOSED / CONFIRMED / CANCELLED |
| result | 空 / OK / 原接口错误码 |
| expires_at, created_at, decided_at, reported_at | |

- 约束：status 取值检查；索引 (store_id, turn_id)。
- 过期不改状态，读取和确认时比较 `expires_at`。
- 保留期和 `agt_turn` 一样不含个人信息，不随注销删除；`subject_key` 是哈希。

`agt_turn` 加 `cards` 整数（本轮出了几张），运行记录显示。

## 3. 设置

`AgtSettings` 加 `card_minutes`（10，1~60）、`turn_cards`（3，1~10）。工具开关沿用 `disabled_tools`，`ToolName` 加 6 个提议工具。

## 4. 提议工具（`tools.py`，`mutates=True`）

| 工具 | 参数（模型给的） | 谁 | 后端解析 | 卡片 params |
|---|---|---|---|---|
| propose_call_staff | type: CALL/TEACH/RULES/CLEAN | SEATED | `ses.my_current` 取本桌桌号；不在桌 → NOT_SEATED | {type} |
| propose_wish | game（中文名） | SEATED | `_find_title` | {title_id} |
| propose_reserve | date?, time?, party_size? | 已登录的 VISITOR、SEATED | 只做格式校验，不查空位 | {date,time,size} |
| propose_open_game | game | 已登录的 VISITOR、SEATED | `_find_title` | {title_id} |
| propose_claim_ticket | table（桌号）, type? | STAFF/MANAGER + `ops.ticket.handle` | `ops.list_tickets("open")` 按桌号和类型筛；0 条 → NOT_FOUND，多条 → AMBIGUOUS 并列出类型 | {ticket_id} |
| propose_reshelve | copies（盒子编号列表，1~20） | STAFF/MANAGER + `gam.reshelve` | `gam.list_copies(status=TO_RESHELVE)` 按编号对上；对不上的列为 NOT_FOUND | {copy_ids} |

- 每个工具：解析成功 → 在**自己的事务**里写 `agt_card`，返回 `Card(kind="CONFIRM", data={card_id, action, display, expires_at})`；给模型 `{"card": "已生成，等待用户点确认", "instruction": "不要说已经办好"}`。
- 一轮的卡片数到 `turn_cards` 后，工具返回 `TOO_MANY_CARDS`，不再生成。
- 系统提示加一条：改数据的事只能用 propose_ 工具出卡片，然后告诉用户"请点卡片上的确认"。

## 5. 接口

| 接口 | 说明 |
|---|---|
| `POST /agt/cards/{id}/confirm` | 本人、PROPOSED 或 CONFIRMED、未过期、工具未关闭、`tool.allowed(本人)` → 记 CONFIRMED（已确认的直接返回）；返回 `{action, params}`。过期 409 `AGT_CARD_EXPIRED`，已取消 409 `AGT_CARD_CANCELLED`，关闭或无权限 403 `AGT_CARD_DENIED`，别人的 404 |
| `POST /agt/cards/{id}/cancel` | 本人、PROPOSED → CANCELLED；已确认的 409 |
| `POST /agt/cards/{id}/result` | 本人、CONFIRMED；body `{ok, code?}`，只记第一次；用于运行记录 |

- 三个接口都要求登录（`SELF` 清单）；确认按卡片编号天然幂等，不另带幂等记录（`api-conventions` 允许：状态转换本身幂等）。
- 运行记录 `RunRow` 加 `cards`、`confirmed`、`executed`（成功数）。

## 6. 小程序

- `AgentAnswer` 新增 CONFIRM 卡片：标题、内容、"由助手生成"、确认 / 取消；状态：待确认、处理中、已完成、已取消、出错（显示原接口错误文案）、已过期。
- `services/agt.ts`：`confirmCard`、`cancelCard`、`reportCard`。
- 执行表（`services/agtCards.ts`）按 action 调用现有 service：`ops.call`、`games.wish`、`ops.claim`、`games.reshelve`；打开页面：`nav.to(ReserveNew?date&time&size)`、`nav.to(C03Game?id)`。`services/api.ts` 的 `CallOptions` 加 `idempotencyKey`、`requestId`，相应 service 函数透传。
- 预约页 `ReserveNew` 支持 `date`、`time`、`size` 预填（只预填，用户仍可改）。
- 中英日文案。

## 7. 测试

- 后端 `tests/agt/test_cards.py`：AC-01~12（原接口用现有 HTTP 客户端以卡片编号为幂等键调用）。
- 小程序：执行表的单元测试（action → 调用哪个 service、带哪个幂等键）。
- 真实模型小测：5~8 个"帮我办"类问题，硬上限 0.1 元。

## 8. 风险

- 客户端可以不经过确认直接调原接口——这本来就是用户自己有权做的操作，卡片不放宽权限，所以不是漏洞；卡片只是"由助手起草"。
- 确认和执行是两次请求，结果上报可能丢失：只影响运行记录里的"执行结果"，不影响业务数据。
