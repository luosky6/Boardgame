# I0 IoT 模拟输入与影子模式 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 后端：新模块 `app/iot/`（schema `iot`）

- models：`device`（密钥哈希、最后心跳 / 观测、离线标记）、`read_zone`（table_id / shelf_zone_id 不建跨模块外键）、`antenna_port`（唯一 (device_id, port)）、`ingest_batch`（唯一 (device_id, batch_id)，存第一次的结果，重放安全）、`observation`（原始观测，索引 (epc, read_at)）、`tag_state`（每个 EPC 一行：状态、候选 / 确认区域、时刻、证据）、`suggestion`（部分唯一 (copy_id) WHERE OPEN）。迁移 0039。
- service：`devices.py`（档案、密钥）、`ingest.py`（校验、去重、入库、触发推断）、`inference.py`（纯函数 `decide` + 落库）、`binding.py`（影子模式建议、过期、接受、忽略、统计）、`health.py`（离线检查，发 `DEVICE_OFFLINE` / `DEVICE_ONLINE`）、`settings.py`（`iot.inference` / `iot.binding` / `iot.health`）。
- 跨模块：GAM 新增 `copies_by_epc(epcs)`、`placement_of(copy_ids)`（当前在哪张桌）；SES `open_session_ids(table_ids)`（已有 `lock_open_session`，再加只读批量版）；登记走 `gam.place(...)`；OPS 订阅 `DEVICE_OFFLINE` / `DEVICE_ONLINE` 打开、关闭异常 DEVICE_OFFLINE。
- jobs：`iot.inference.tick`（每分钟：MISSING、建议过期）、`iot.health.check`（每分钟）、`iot.observation.purge`（每天）。
- 设备鉴权：请求头 `X-Device-Key` → 哈希查设备（不走员工会话）。
- `app/iot/sim.py`：场景生成器；`scripts/iot-sim.py` 调用上报接口。
- 测试：`tests/iot/`（I0-AC-01~06）。

## 2. 后台

- 新页面 M-14「设备」（侧栏"设备"）：分页 设备与端口、区域、标签状态、建议（登记 / 忽略）、影子模式统计、设置。

## 3. 文档

- ADR 0009（I0 上报用 HTTPS，MQTT 延后）；rfid.md §3 补实现说明；erd、events、permissions、state-machines（DEVICE_OFFLINE 已有）、IA M-14、operations（任务、模拟网关用法）、handover（接真实网关）、open-questions 120 起、SPEC 路线表与变更记录、CHANGELOG、CLAUDE.md。
