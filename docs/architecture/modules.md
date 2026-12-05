# 模块接口

> 状态：**已冻结 v1**（议程 D4，2026-12-05；2026-12-06 按 core-flow v2 修订SES、TXN 接口说明） · 更新：2026-12-06 · 关联：全部模块 · SPEC §7
> 这里列的是**模块之间**调用的公开 service（Python 层面），不是给前端的 HTTP API。HTTP API 由各模块的路由层提供，契约见 OpenAPI。
> 模块的职责见 [overview.md](overview.md) §3，事件见 [events.md](events.md)。

## 1. 规则

- 一个模块只能 import 其他模块的 `service` 包（ADR 0002），由 import-linter 检查。
- 本文件列出的方法就是该模块的全部公开接口；新增方法时先改本文件。
- 公开方法的参数和返回值使用只读的数据对象（DTO），不返回 ORM 对象。
- 同一个 HTTP 请求内的同步调用共享同一个数据库事务。
- **依赖方向不能成环。** 需要反方向通知时，一律用事件。

## 2. 依赖方向

```
PLT ◄── 所有模块（审计、通知、配置、幂等、outbox）
IAM ◄── STR
SES ──► STR、IAM、TXN
TXN ──► STR（只读桌型）、MBR
GAM ──► STR、SES（只读：在桌登记时查询桌位会话）
RSV ──► STR、IAM
OPS、DAT ──► 只订阅事件，必要时只读调用其他模块
IOT ──► GAM（在桌登记接口）
```

## 3. 各模块对外接口

### PLT 平台

| 方法 | 用途 |
|---|---|
| `audit.record(actor, action, target, reason, before, after)` | 写审计日志 |
| `events.publish(event)` | 在当前事务内写 outbox |
| `notify.send(recipient, template, payload, channels)` | 通知（站内、平板、订阅消息，经适配层） |
| `config.get(store_id, key, at)` | 读取某时刻生效的配置版本 |
| `idempotency.run(scope, key, fn)` | 接口幂等包装 |

### IAM 身份

| 方法 | 用途 |
|---|---|
| `get_user(user_id)` / `get_users(ids)` | 用户基本信息（不含手机号） |
| `resolve_credential(token)` | 凭证 → user_id |
| `get_staff(user_id, store_id)` | 当前用户的员工身份和权限点 |
| `has_permission(staff_id, permission_code)` | 权限判断 |

### STR 门店

| 方法 | 用途 |
|---|---|
| `get_table(table_id)` / `list_tables(store_id)` | 桌位档案和 `service_status` |
| `resolve_table_tag(token)` | 桌位二维码 / NFC → table_id |
| `get_shelf_zone(zone_id)` | 货架信息 |

### SES 营业会话

| 方法 | 用途 |
|---|---|
| `get_open_session(table_id)` | 桌位当前未关闭的会话（无则返回空） |
| `get_session(session_id)` | 会话及玩家摘要 |
| `get_active_seat(user_id)` | 用户当前计费中的玩家 |
| `is_user_at_table(user_id, table_id)` | 用户是否在这张桌绑定了计费中的玩家（GAM 用来校验顾客登记在桌） |
| `list_active_seats(store_id)` | 计费中的玩家（OPS 超时检查用） |
| `release_if_empty(session, table_session)` | 会话里没有计费中的玩家时释放（S5 结账完成后由 SES 自己调用） |
| `register_bind_check(fn)` | 绑定前的检查钩子，其他模块注册（S5 起 TXN 注册"有欠款不能绑定"，R18），返回错误时 409 `SES_BIND_BLOCKED` |

SES 也向 STR 注册"桌位正在使用不能停用"、向 IAM 注册"正在计时不能注销"的检查（`app/ses/hooks.py`）。

### GAM 桌游资产

| 方法 | 用途 |
|---|---|
| `get_copy(copy_id)` / `resolve_asset_tag(token)` | 库存信息；标签 → 库存公开信息（S3 已实现） |
| `list_placements(table_session_id)` | 某桌位会话上的在桌桌游 |
| `place(copy_id, table_id, actor)` | 登记在桌（IOT 也调用此接口） |
| `move_placements(copy_ids, to_table_id, actor)` | 随换桌一起移动 |
| `get_title(title_id)` / `search_titles(...)` | 作品目录（S3 已实现；顾客只看到上架作品） |
| `list_copies(...)` / `change_status(copy_id, ...)` | 库存列表与状态（S3 已实现） |
| `issue_tag` / `revoke_tag` | 盒子标签发放与撤销（S3 已实现，后台调用） |
| `preview` / `run_import` | CSV 批量导入（S3 已实现；种子数据也走这里） |

### TXN 计费与交易

| 方法 | 用途 |
|---|---|
| `quote(store_id, bill_to_user_id, seat_items, at, pay_with_wallet)` | 生成报价订单。`seat_items` 由 SES 传入：每个玩家的分段（桌位、起止时间）、绑定的用户（可空，会员价按配置取玩家本人或付款的用户）；TXN 向 STR 查询桌型，不读 SES 的表 |
| `requote(order_id, at)` | 作废旧订单，生成新报价 |
| `void(order_id, reason)` | 作废订单 |
| `create_debt_order(...)` | 代结账，生成 OUTSTANDING 订单 |
| `has_outstanding_debt(user_id)` | 是否有欠款（绑定玩家前校验） |
| `get_order(order_id)` | 订单摘要 |

### MBR 会员

| 方法 | 用途 |
|---|---|
| `get_active_memberships(user_id, at)` | 有效权益（计费时使用） |
| `redeem(membership_id, order_id, seat_id, amount_fen)` | 核销，同步调用 |
| `wallet_debit(user_id, amount_fen, ref, idempotency_key)` / `wallet_credit(...)` | 储值扣款 / 退回，同步调用 |

### RSV 预约与组局

| 方法 | 用途 |
|---|---|
| `get_reservation(id)` / `get_party(id)` | 锁桌时关联前校验 |
| `list_today_arrivals(store_id)` | 店员锁桌向导里展示待到店的预约和拼团 |

### OPS 运营 / DAT 数据

只订阅事件，对其他模块不提供写接口。
- OPS 提供 `create_ticket(...)`，供顾客端呼叫服务的路由调用。
- DAT 提供报表查询接口，只给后台路由使用。
