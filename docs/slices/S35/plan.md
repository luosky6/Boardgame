# S35 按桌游算分与讲解目录 — 技术方案（plan）

> 状态：**已审核（自审通过，待用户复核），实施中** · 更新：2026-12-29
> 对应规格：[spec.md](spec.md)（已冻结 v1）

## 1. 涉及模块

| 模块 | 改动内容 | 对外新增的接口 / 事件 |
|---|---|---|
| RUL | 计分表的表、计算、发布和停用；`app/rul/score.py` 是纯函数，不读数据库 | 路由见 §3；无事件 |
| GAM | 对局多存计分表编号和明细；给同桌写得分 | service `record_scored(...)`，RUL 调用 |
| SES | 查当天是否入过座 | service `was_seated(user_id, business_day)` |

依赖方向 RUL → GAM、SES，和现状一致；GAM 不知道 RUL。

## 2. 数据库

迁移 0076 `rul_score_sheet`，只新增：

- `rul.score_sheet`：id, store_id, edition_id, version_no, status, content(jsonb，计分项、平局、试算题), basis(jsonb，引用条目的内容指纹), created_at, published_at。唯一 (store_id, edition_id, version_no)；同一版本最多一份 PUBLISHED（部分唯一索引）。
- `gam.game_match` 增加 `score_sheet_id`（不建外键，跨模块）、`score_detail`(jsonb)；`gam.match_participant` 增加 `score_column`（明细里哪一列是自己）。都可空。

状态：草稿 DRAFT、已发布 PUBLISHED、待复核 REVIEW、停用 DISABLED，另有被新版取代的 RETIRED。取代的仍能把填到一半的算完，停用和待复核的不能。

## 3. API

| 方法 | 路径 | 调用方 | 权限 | 幂等 | 说明 |
|---|---|---|---|---|---|
| GET | `/rul/sheets/{edition_id}` | 顾客、店员 | 当天入过座，或 `rul.ask` | — | 计分表、可选人数、本桌人数、依据、本桌扩展提示 |
| POST | `/rul/sheets/{sheet_id}/score` | 同上 | 同上 | 不写库，不需要 | 算一次 |
| POST | `/rul/sheets/{sheet_id}/match` | 顾客 | 同上，存自己的 | 幂等键 | 重算并存成对局 |
| GET | `/rul/sheets` | 店长 | `rul.manage` | — | 全部计分表，带发布前检查结果 |
| POST | `/rul/sheets/{sheet_id}/publish`、`/disable` | 店长 | `rul.manage` | 幂等键 | 发布（也用于复核后恢复）、停用；写审计 |

`GET /rul/games` 每款多一个 `has_sheet`。草稿用命令行导入：`python -m app.rul.cli sheet <文件>`。

## 4. 事件

无。

## 5. 前端

| 终端 | 页面 / 组件 | 说明 |
|---|---|---|
| 小程序 | `components/ScoreSheet`，页面 `C24Score`、`S19Score` | 逐项填、总分表、追问平局、存对局 |
| 小程序 | `RulesChat`、`LessonFlow` | "算分"按钮；讲解目录 |
| 小程序 | C-06、C-18 | 本桌桌游的"算分"；对局展开各项得分 |
| 后台 | 规则库页 | 计分表列表、试算结果、发布、停用 |

填到一半的内容和讲解进度一样存在本机 6 小时。

## 6. 适配层

只用现有的本机存储和页面跳转。

## 7. 测试策略

- 纯函数：各种计分项、平局、逐轮、没填、非法输入；5 款计分表的全部试算题（AC-01~06）。
- 接口：权限、重算、同桌、幂等、发布检查、规则库换版（AC-07~13）。
- 前端纯函数：填写状态的保存和恢复、目录分组（AC-14~16）；再在浏览器里走一遍。

## 8. 风险与备选

- **计分表内容进仓库**：放 `backend/seeds/score_sheets/*.json`，只有计分项名称、数字和自己写的说明，不含规则原文，CI 才能跑试算题。
- **规则理解错**：试算答案由人按规则书算，发布前由店长确认。
- **以后加拍照识别**：计算接口只收数量，不管数量从哪来；识别只需要预填同一张表，由玩家核对，公式不变。本切片只预留接口 `POST /rul/sheets/{sheet_id}/photo` 和 `adapters/score_photo.py`，返回 409 `RUL_PHOTO_OFF`；前端看 `photo` 字段，为 false 就不显示入口。
