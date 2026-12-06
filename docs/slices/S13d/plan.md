# S13d 外部数据 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 后端（全部在 DAT 模块）

- models：`WeatherDay`（唯一 (store_id, day)）、`SchoolPeriod`；迁移 0038。
- `app/dat/adapters/weather.py`：`WeatherProvider` 协议、`NoneProvider`、`MockProvider`（按日期哈希生成固定数据）；`Settings.weather_provider`（环境变量 `WEATHER_PROVIDER`，默认 none）。
- `service/external.py`：天气增改删、CSV 导入、校历增改删（重叠检查在门店咨询锁内）、`fetch_missing`（定时任务用）、`report`（人次用 `ses.stat_seats`，收入用 `txn.daily_report`，节假日用 `txn.holidays_between`，营业用 `str_service.business_hours_on`）。
- jobs：`dat.weather.fetch` 每小时。
- api：§5；权限点 `dat.external.manage`（店长预设角色有全部权限）。
- 测试：`tests/dat/test_external.py`（AC-01~06）；`make api`。

## 2. 后台

- M-02 运营分析加「外部因素」分页：区间选择、覆盖率、分组汇总表、每天明细（可点编辑天气）、CSV 导入。
- M-06 规则配置中心加「校历」分页。

## 3. 文档

- erd、permissions、operations（任务、`WEATHER_PROVIDER`）、metrics（外部因素口径）、handover（接真实天气服务）、IA、open-questions 116 起、SPEC v1.49、CHANGELOG、CLAUDE.md。
