# S9c 数据质量、导出与备份恢复 — 方案（plan）

> 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 后端

- DAT：`models.QualityIssue`、迁移 0024；`service/quality.py`（每日覆盖率、扫描、忽略、列表）；`service/exports.py`（四种 CSV，流式拼接字符串，行数上限 = 31 天的数据量，不分页）；`service/backups.py`（读 `backup_dir` 列文件）；`jobs.py` 加 `dat.quality.scan`；`api.py` 加接口；`DatSettings` 加阈值。
- 各模块在 `service/stats.py` 加只读接口（见 spec §7a），只查自己的表；PLT 在 `service/` 下加 `stats.py`。
- `core/config.py` 加 `backup_dir`。
- `app/dbtools.py` 加 `verify --url <恢复库> --against <正在用的库>`。

## 运维

- `infra/docker-compose.yml` 加 `backup` 服务（postgres:18，shell 循环：pg_dump → 校验 → 改名 → 清理），后端只读挂载同一目录。
- `scripts/restore.sh`、`scripts/restore-drill.sh`；Makefile 加 `restore-drill`。

## 前端

- 后台 `pages/quality`（M-11）、`pages/system`（M-13）；`main.tsx` 注册；`menu.ts` M-13 权限加 `dat.export`。

## 风险

- 导出量：31 天的玩家和事件在单店规模下几千行，一次生成即可。
- 备份服务的 shell 循环在容器重启时立即备份一次：可以接受（多一份，按保留份数清理）。
