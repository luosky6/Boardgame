# S27c 门店助手：经营分析 — 方案（plan）

> 状态：自审通过 · 更新：2026-12-22 · 规格：[spec.md](spec.md) · 需求 ID：AGT-04

## 1. 做法

- 不新建表、不加迁移。
- DAT 公开只读的报表函数（`app/dat/service/__init__.py` 增加导出，modules.md 登记）：`overview`、`ops_report`、`channel_report`、`forecast`、`payback`、`purchase_advice`。DAT 不依赖 AGT，不成环。
- AGT `tools.py` 新增 6 个工具（`analyze_*`），受众 STAFF / MANAGER，权限点 `dat.report.view`。每个工具把报表结果**截短、挑字段**后交给模型，附 `source`（报表代码）和 `range`。
- 卡片 `Card(kind="ANALYSIS", data={report, start, end})`；小程序按报表代码显示名称和"以后台报表为准，仅供参考"。
- 提示词加第 6 条（spec §4）。
- 日期参数：`start`、`end`（YYYY-MM-DD），可省；省略时 `end = 营业日 − 1`、`start = end − 6`。只给一个时按同一天。报表自己的范围检查和错误码不改（`DAT_RANGE` 等），工具捕获后返回给模型。

## 2. 字段挑选

| 工具 | 给模型的字段 |
|---|---|
| analyze_overview | current / previous：money.report 的 revenue_fen、seat_time_fen、product_fen、membership_fen、rental_fen、refund_fen、折扣合计；traffic 的 visits、customers、new_customers、member_share、stay_avg_minutes、table_util、seat_util；games 的 placements、turnover、top_titles 前 5（名、次数）、idle_count；≤31 天时 daily_visits |
| analyze_ops | OpsReport 原样（本来就是汇总） |
| analyze_channels | rows 按 new_users 倒序前 10（name、opens、new_users、arrived、arrival_rate）、total_new_users、unattributed_new_users |
| analyze_forecast | days（day、open、visits、revenue_fen）、mae_visits、mae_revenue_fen、history_days |
| analyze_payback | 合计三项；titles 按 payback 排序，最快、最慢各 5（name、copies、cost_fen、income_fen、plays、payback） |
| analyze_purchase | restock、buy、idle 各前 5（只留名称、编号、次数、理由类字段） |

- 统一经过 `scrub`（S27a）：去个人字段、时间转当地时间。
- 比率字段为空时保持空（`None`），不转 0（AC-06）。

## 3. 前端

- `AgentAnswer` 加 ANALYSIS 卡片：报表名（6 个，中英日）、时间范围、提示"数字来自后台报表；分析和建议仅供参考"。
- 后台"门店助手"页工具开关加 6 项。

## 4. 测试

- `tests/agt/test_analysis.py`：AC-01~08；用 HTTP 之外的直接工具调用验证字段和截短；用模拟模型验证工具清单按权限过滤。
- 真实模型小测：店长 5~6 个经营问题，硬上限 0.1 元；在种子库上先造少量营业数据（入桌、结账）。
