# S13a 运营报表与获客渠道 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 后端

- OPS：`service/stats.py` 新增 `stat_tickets(t0, t1)`、`stat_exceptions(t0, t1)`（返回 dataclass 列表）；未满足需求复用 `registrations`，新增 `unmet_counts(first, last)`。
- RSV：`service/stats.py` 新增 `stat_reservations(t0, t1)`、`stat_parties(t0, t1)`。
- GAM：`rentals.stats(t0, t1)`。
- DAT：`service/ops_report.py` 汇总（人次用 `ses.stat_seats`）；`service/channels.py`（活动、渠道增改、报表、`on_user_registered`、`on_user_deleted`）；models 三张表；schemas；api；hooks 订阅 `USER_REGISTERED`、`USER_DELETED`；`EVENT_NAMES` 加 `channel_open`；指标字典加运营指标。
- IAM：`LoginIn.channel`；`find_or_create_user` 新建时把 channel 放进 `USER_REGISTERED` payload；权限点 `dat.channel.manage`（店长预设角色有全部权限，不需要数据迁移）。
- 测试：`tests/dat/test_ops_report.py`（S13a-AC-01~05）、`tests/dat/test_channels.py`（S13a-AC-06~08）；`make api`。

## 2. 小程序

- 启动页读取 `ch` 参数：存本地（`acq.channel`，带时间，7 天有效），上报 `channel_open`；`session.login` 带上 channel。
- nginx `/c/<编号>` → `/m/#/pages/index/index?ch=<编号>`。

## 3. 后台

- M-02 加"运营"分页（报表）和"渠道"分页（活动、渠道管理，链接与二维码，渠道报表）。

## 4. 文档

- metrics §6 已实现说明、tracking 事件清单加 `channel_open`；erd、events、permissions、IA（M-02）；open-questions；SPEC 路线表拆分 S13、变更记录 v1.46；CHANGELOG；handover（小程序迁移：scene 参数）；CLAUDE.md。
