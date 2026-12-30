# 运维手册

> 状态：生效 · 更新：2026-12-14 · 关联需求：PLT-04、DAT-06、M6 · SPEC：§11.2 · 切片：[S11](../slices/S11/spec.md)

日常运维都在服务器的部署目录下执行，环境文件已按 [deployment.md](deployment.md) 配好。所有命令都要带上环境：`env=prod`（正式）或 `env=test`（验收），下文以 `env=prod` 为例；直接运行 `scripts/` 里的脚本时写 `BG_ENV=prod`。

## 1. 日常检查（每天开店前）

| 看哪里 | 正常 | 异常时 |
|---|---|---|
| 后台 **M-13 系统状态** | 后端、数据库正常；调度器运行；各定时任务最近一次成功；事件投递积压为 0、没有失败 | 见第 5 节 |
| M-13 备份列表 | 最近一次备份在 `BACKUP_INTERVAL_HOURS` 之内 | 见第 4 节 |
| **M-11 数据质量** | 昨天的采集覆盖率在阈值以上，没有新的质量问题 | 按问题提示让店员补登记，或填原因忽略 |
| 店员端 **S-08 异常** | 昨天的未结账、坏账、超时都已处理 | 交给店长 |
| `df -h` | 磁盘剩余 20% 以上 | 清理旧镜像：`docker image prune` |

命令行快速检查：

```bash
curl -fsS https://<域名>/health && curl -fsS https://<域名>/ready
```

`/health` 只表示后端进程在；`/ready` 还检查数据库连接和迁移是否最新。

## 2. 服务管理

| 操作 | 命令 |
|---|---|
| 启动 / 重新构建 | `make up env=prod` |
| 停止 | `make down env=prod` |
| 查看日志 | `make logs env=prod` |
| 看容器状态 | `make compose env=prod args="ps"` |
| 只重启后端 | `make compose env=prod args="restart backend"` |

服务都设置了自动重启，服务器重启后不用手动启动。

## 3. 日志

- 后端日志是 JSON 结构化日志，写到容器标准输出；访问日志**不记录查询参数、来源地址和路径里的码值**（S48）。Nginx 的行里 `req=` 是请求 ID，`limit=REJECTED` 是被限流，`502` 或 `504` 是后端连不上或超时；这两种情况不再写进 Nginx 错误日志。
- **日志里没有个人资料**（手机号、昵称、openid 都不记录），只有用户 ID、请求 ID 和业务编号（硬性规则 9）。
- 每个请求有请求 ID：响应头 `X-Request-ID`，接口出错时响应体里也有 `request_id`，页面错误提示里可以看到。用它查日志：

  ```bash
  make logs 2>&1 | grep <请求 ID>
  ```

- Docker 默认日志不轮转。在 `/etc/docker/daemon.json` 设 `"log-opts": {"max-size": "50m", "max-file": "5"}` 后重启 Docker。

## 4. 备份与恢复

- **自动备份**：`make up` 会启动 `backup` 服务，每 `BACKUP_INTERVAL_HOURS`（默认 24）小时 `pg_dump` 一次到该环境的备份目录（`backups/prod/`、`backups/test/`，或 `BACKUP_HOST_DIR`），保留最新 `BACKUP_KEEP`（默认 14）份，写完会校验能否读出。每份 `<库名>-<时间>.dump` 旁边有同名的 `.files/` 目录，是店长上传的文件和规则书（S32）；没变的文件用硬链接，不重复占空间。旁边的 `.manifest` 是恢复后核对数据用的清单（S43），只有表名和数字。`.dump` 和 `.files/` 缺一就不算完整备份，后台会报"备份过期"，原因看 `backup` 容器日志。
- **手动备份**（升级前必做）：`make backup env=prod`。
- **异地保存**：备份目录只在本机，**接手方必须把它（包括 `.files/` 和 `.manifest`，用 `rsync -H` 可保留硬链接）定期同步到另一台机器或对象存储**并加密（[open-questions](../quality/open-questions.md) #67）。备份含个人资料（手机号已加密，但仍按个人资料处理）。
- **恢复演练**（每月一次）：`make restore-drill env=prod`。恢复到临时库，按备份时的清单逐表核对行数、内容和金额合计，再核对上传的文件，不碰正在用的库。有差异时写明是哪张表、差多少，退出码非 0。S43 之前的备份没有清单，会提示没法核对数据是否完整，退出码 4，不算通过。
- **真正恢复**（覆盖正在用的库，会先自动备份当前库，并要求输入库名确认）：

  ```bash
  BG_ENV=prod ./scripts/restore.sh backups/prod/<文件> --into-live
  ```

  同名的 `.files/` 会一起放回文件卷：只补充和覆盖，不删除多出的文件。

  只能恢复与当前代码迁移版本一致或更旧的备份；更旧的备份恢复后，后端重启时会自动执行迁移。

## 5. 事件与定时任务

模块之间的事件写在数据库的 outbox 里，由后端进程内的分发器投递；定时任务也在后端进程内运行（[ADR 0007](../architecture/adr/0007-deployment.md)）。

| 定时任务 | 频率 | 作用 |
|---|---|---|
| `rsv.sweep` | 每分钟 | 预约超时释放、爽约 |
| `rsv.party.sweep` | 每分钟 | 拼团截止、成团或取消 |
| `ops.overtime` | 每分钟 | 超时未结账进入异常 |
| `gam.wishlist.remind` | 每 5 分钟 | 想玩的桌游有货提醒 |
| `gam.rental.sweep` | 每 5 分钟 | 租借到期提醒、逾期、押金过期取消 |
| `gam.inspection.sweep` | 每小时 | 按配件检查设置给在架的库存生成检查任务（S13c） |
| `mbr.segments` | 每小时 | 当前营业日还没刷新过就刷新顾客画像，并执行自动化运营规则 |
| `iam.purge_expired` | 每小时 | 清理过期的身份码和后台登录票据 |
| `dat.analytics.rollup` / `dat.reports.generate` / `dat.quality.scan` | 每小时 | 埋点汇总、个人报告、数据质量扫描 |
| `dat.weather.fetch` | 每小时 | `WEATHER_PROVIDER` 不是 `none` 时，给昨天、今天还没有手工或导入记录的补天气（S13d） |
| `iot.inference.tick` | 每分钟 | 没有新读数的标签满 `missing_seconds` 转 MISSING；影子模式建议过期（I0） |
| `iot.health.check` | 每分钟 | 设备满 `offline_seconds` 没上报判离线，打开 OPS 异常（I0） |
| `iot.observation.purge` | 每天 | 删除超过保留期的原始 RFID 读数（I0） |
| `dat.analytics.purge` | 每天 | 清理超过保留期的原始埋点 |

- M-13 显示每个任务最近一次运行的时间和结果。任务失败会在下一个周期自动重试；连续失败时看日志里该任务名的错误。
- 事件投递失败会重试（最多 8 次，间隔递增），之后标记为失败。修好原因（例如适配器配置）后，在 M-13 点"全部重新投递"（填原因、记审计）；已经成功的订阅者不会重复执行。
- 后端只能单实例运行（多实例时 WebSocket 推送和调度需要改造，ADR 0007）。

## 6. 升级与回滚

见 [deployment.md](deployment.md) §6。要点：先 `make backup env=prod`；推到对应分支自动部署，或 `git pull && make up env=prod`；迁移失败时后端起不来但数据不变；带迁移的版本回滚要恢复升级前的备份。

## 7. 密钥与配置变更

| 配置 | 能否更换 | 说明 |
|---|---|---|
| `APP_SECRET` | **不能随意更换** | 加密已保存的手机号。更换前需要写迁移脚本用旧密钥解密、新密钥重新加密；直接换会导致手机号无法解密 |
| 内置管理员 `admin` 的密码 | 随时 | 忘记或泄露时重置：`make compose env=prod args="exec backend python -m app.dbtools reset-admin-password"`，恢复为 `ADMIN_INITIAL_PASSWORD` 并要求下次登录改密码（记审计） |
| 员工的账号密码 | 随时 | 店长在 M-09 对该员工"重置密码"，设临时密码，对方下次登录必须修改；旧的后台登录立即失效 |
| `SITE_PASSWORD`（验收环境） | 可以 | 改 `.env.test` 后 `make up env=test`，所有人重新输入；不能含冒号 |
| `POSTGRES_PASSWORD` | 可以，但要两处改 | 先在数据库里 `ALTER USER` 改密码，再改环境文件并 `make up env=prod` |
| `APP_DB_PASSWORD` | 可以 | 改环境文件后 `make up env=prod`：后端启动时的授权一步会把运行时账号的密码改成新值（[ADR 0011](../architecture/adr/0011-runtime-db-role.md)） |
| `ADMIN_INITIAL_PASSWORD` | 可以 | 只在内置管理员首次建立和重置密码时用到；正式环境至少 12 个字符的随机值，不能是 `123456`（否则后端拒绝启动） |
| `PUBLIC_BASE_URL`（换域名） | 可以 | 改完 `make up env=prod`，然后在 M-04 **重新发放全部桌位标签**并重新打印；小程序后台的扫码规则、服务器域名一起改 |
| 微信、支付、群机器人密钥 | 可以 | 改 `.env.prod` 后 `make up env=prod`；旧密钥在对应平台作废 |
| 价格、会员、优惠等业务规则 | 在后台改 | M-06 发布新版本，已有订单和已购权益按原版本执行 |

## 8. 常见故障

| 现象 | 先查 | 处理 |
|---|---|---|
| 后台提示"密码错误次数过多" | M-12 审计 `iam.admin.password_locked` | 等 15 分钟；员工账号由店长在 M-09 重置密码，`admin` 用重置命令（第 7 节） |
| 验收环境所有接口都是 401 | 浏览器是否输过站点密码 | 刷新页面重新输入站点密码（改过 `SITE_PASSWORD` 后旧 Cookie 失效） |
| 页面打不开 | `make compose env=prod args="ps"`；`/health` | 容器没起来看 `make logs env=prod`；证书过期见 deployment.md §4 |
| 后端反复重启 | `make logs` 里最后的错误 | 迁移失败（数据与迁移不符，联系开发）；`prod` 启动检查失败（按提示补 `.env`） |
| 店员端桌况不实时 | 浏览器网络面板 `/api/v1/plt/stream` | Nginx 不能缓冲 SSE（已配置）；外层再有代理时同样要关缓冲、加长超时 |
| 支付后一直"处理中" | M-08 该支付状态；日志里回调的请求 ID | 回调地址不可达或验签失败；适配器的 `query` 会主动查单兜底 |
| 通知没收到 | M-13 事件投递失败数；日志 `notify` | 订阅消息需用户授权，每次授权只能发一次 |
| 磁盘满 | `df -h`、`du -sh backups` | 调小 `BACKUP_KEEP`；`docker system prune`（不加 `--volumes`） |
| 时间显示差 8 小时 | 服务器 NTP | 数据库存 UTC，页面按上海时间显示；不要改容器时区 |
