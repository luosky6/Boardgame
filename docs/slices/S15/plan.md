# S15 经营预测 — 方案（plan）

> 更新：2026-12-07 · 规格：[spec.md](spec.md)

| 位置 | 改动 |
|---|---|
| `backend/app/dat/service/forecast.py` | 纯函数 `predict(history, targets, params)`、`backtest(...)`；异步 `forecast(session, days)` 调 `external.report` 取一次数据 |
| `backend/app/dat/schemas.py` | `DatSettings` 加 5 个参数；`Forecast`、`ForecastDay` |
| `backend/app/dat/api.py` | `GET /forecast` |
| `backend/tests/dat/test_forecast.py` | 纯函数用构造的 `ExternalDay` 测分档、天气、回测；接口测范围和权限 |
| `apps/admin-web/src/pages/analytics/Forecast.tsx` | 新分页 |
| `packages/api-client` | `make api` 重新生成 |

模块边界：只用本模块的 `external.report`（它已经通过 SES、TXN、STR 的公开 service 取数）。
