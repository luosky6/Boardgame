# S18 积分与徽章 — 方案（plan）

> 状态：自审通过 · 更新：2026-12-08 · 规格：[spec.md](spec.md)

## 1. 模块分工

| 模块 | 改动 |
|---|---|
| MBR | 新表（迁移 0046）：`points_lot`、`points_ledger`、`points_referral`、`points_reward`、`points_redemption`、`user_badge`；配置 `mbr.points`、`mbr.badges`；订阅事件发积分、查徽章；定时任务处理过期和兑换单作废 |
| TXN | 只读接口 `points_basis(order_id)`：订单实付和各用户的分配权重；`order_refund_ratio` 由退款事件的金额和订单实付直接算 |
| GAM | `rate()` 首次给某作品打分时发 `TITLE_RATED`；只读接口：用户打分作品数、带某机制的玩过作品数 |
| SES | 只读接口：用户有绑定的营业日数 |
| IAM | 登录接口新增可选 `ref`（邀请人用户编号），只在新建账户时放进 `USER_REGISTERED` |

## 2. 表

| 表 | 关键列 | 说明 |
|---|---|---|
| `points_lot` | user_id, amount, remaining, expires_at(可空), source_key(唯一) | 每笔获得一条；remaining 只在用户锁内改；先用最早过期的 |
| `points_ledger` | user_id, delta, balance_after, kind, source_key, ref_type, ref_id, note, created_by | 只追加；kind：EARN_SPEND / EARN_VISIT / EARN_RATING / EARN_REFERRAL / REDEEM / REDEEM_RETURN / REVERSE / EXPIRE / ADJUST |
| `points_referral` | user_id(PK), referrer_id, rewarded_at | 被邀请人 → 邀请人 |
| `points_reward` | name, cost, kind(COUPON/PRODUCT), coupon_template_id, product_id, stock, per_user_limit, active, sort, version | 兑换项 |
| `points_redemption` | reward_id, user_id, cost, kind, code, status(PENDING/USED/CANCELLED/EXPIRED/ISSUED), coupon_id, expires_at, used_at, used_by | 兑换单 |
| `user_badge` | user_id, badge_code, awarded_at；唯一(user, code) | 已获得的徽章 |

- 用户积分余额 = 账本最后一行的 `balance_after`；并发靠 `pg_advisory_xact_lock(mbr.points:<user>)` 串行。
- `source_key` 唯一约束保证事件重放不重复发放。

## 3. 事件订阅（MBR）

| 事件 | 处理 |
|---|---|
| `ORDER_PAID` | 消费积分；被邀请人首次得消费积分时给邀请人发带新人积分；对相关用户检查徽章 |
| `REFUND_ISSUED` | 按比例收回该订单的消费积分 |
| `SEAT_BOUND` | 到店积分（按事件发生时刻所属的营业日） |
| `TITLE_RATED` | 打分积分（每营业日上限）；检查徽章 |
| `USER_REGISTERED` | 有 `referrer_code` 时记录邀请关系 |
| `USER_DELETED` | 删除积分、兑换单、邀请关系、徽章 |

## 4. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/mbr/me/points` | 登录 | 余额、即将过期、规则摘要、邀请码 |
| GET | `/mbr/me/points/ledger` | 登录 | 明细（游标分页） |
| GET | `/mbr/points/rewards` | 登录 | 上架的兑换项 |
| POST | `/mbr/me/points/redeem` | 登录 | 兑换（幂等） |
| GET | `/mbr/me/points/redemptions` | 登录 | 我的兑换单 |
| POST | `/mbr/me/points/redemptions/{id}/cancel` | 登录 | 取消商品兑换单 |
| GET | `/mbr/me/badges` | 登录 | 徽章与进度（顺带检查发放） |
| GET / PUT | `/mbr/points/settings` | `mbr.points.manage` | 获得与过期规则 |
| GET / PUT | `/mbr/badges/settings` | `mbr.points.manage` | 徽章定义 |
| GET / POST / PUT | `/mbr/points/rewards/admin`、`/mbr/points/rewards/{id}` | `mbr.points.manage` | 兑换项管理 |
| GET | `/mbr/points/redemptions/by-code/{code}` | `mbr.points.redeem` | 店员查兑换单 |
| POST | `/mbr/points/redemptions/{id}/use` | `mbr.points.redeem` | 核销 |
| GET | `/mbr/users/{id}/points` | `mbr.points.adjust` | 后台：余额与明细 |
| POST | `/mbr/users/{id}/points/adjust` | `mbr.points.adjust` | 手工调整（需原因） |

## 5. 界面

- 顾客端：C-21 积分、C-22 徽章；C-11「我的」加入口；登录页接收 `ref`。
- 店员端：S-09 更多 → 积分兑换核销。
- 后台：规则配置新页签「积分与徽章」；用户详情加积分卡片。
