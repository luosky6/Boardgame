# S17 桌游采购成本、回本与采购建议 — 方案（plan）

> 状态：自审通过 · 更新：2026-12-08 · 规格：[spec.md](spec.md)

## 1. 模块分工（不跨表）

| 模块 | 改动 |
|---|---|
| GAM | `game_copy` 新增三个采购字段（迁移 0045）；采购信息读写接口；只读统计接口：在用库存及其采购信息、全部在桌记录、租借与库存的对应、想玩人数、作品到店状态与库存数 |
| TXN | 只读统计接口：已付清时长费订单中按玩家的标价桌费；已付清租借费用订单中按租借的净收入 |
| SES | 只读统计接口：按玩家 ID 取计时区间和所在的桌位会话 |
| OPS | 只读统计接口：窗口内按作品统计的 `GAME_UNAVAILABLE` 次数 |
| DAT | `service/payback.py`：分摊计算、指标、采购建议；设置项 `dat.purchase_advice`（plt 配置版本）；接口 |

## 2. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/api/v1/gam/copies/{id}/purchase` | `gam.catalog.manage` | 一份库存的采购信息 |
| PUT | `/api/v1/gam/copies/purchase` | `gam.catalog.manage` | `{copy_ids, purchase_price_fen?, purchased_on?, purchase_channel?}`，只改给出的字段；幂等、写审计 |
| GET | `/api/v1/dat/payback` | `dat.report.view` | 作品级与库存级回本列表 |
| GET | `/api/v1/dat/purchase-advice` | `dat.report.view` | 三类建议与当前设置 |
| GET / PUT | `/api/v1/dat/purchase-advice/settings` | 读：`dat.report.view`；写：`plt.config.manage` | 阈值设置 |

## 3. 分摊算法

- 对每个玩家：
  1. 取其计时区间 `[s, e]`（没结束的用"现在"），以及其桌位会话上与这个区间相交的在桌记录；
  2. 把区间按在桌记录的起止点切成若干段，有 k 盒的段每盒得 `段长 / 总长 × 桌费 / k`；
  3. 用 `Fraction` 精确累加，最后每盒四舍五入到分。
- 计算量：一次取全部已付清的时长费玩家（单店，开业累计在万级以内），在内存里计算。

## 4. 后台

- 库存详情（CopyPanel）新增「采购」区块（只在有 `gam.catalog.manage` 权限时显示），右上「编辑」打开弹窗。
- 库存列表支持多选，勾选后点「设置采购信息」批量设置。
- 「运营分析」新增页签「桌游回本」：
  - 上方三张建议卡（热门补货、新购、闲置处理），右上是「阈值设置」；
  - 下方是作品回本表格，点行展开该作品的库存明细。
  - 组件用 `Detail` 体系和已有表格样式，与定稿协调。
