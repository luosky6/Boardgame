# I0 IoT 模拟输入与影子模式 — 规格（spec）

> 状态：已实现（自审通过，待用户复核） · 更新：2026-12-07
> 需求 ID：IOT-01（设备、天线、区域档案）、IOT-02（网关，本切片只做模拟网关）、IOT-03（观测入库、去重、保留）、IOT-04（区域推断状态机）、IOT-05（只做影子模式和人工核验队列，不自动绑定）、IOT-07（设备健康、离线告警） · 覆盖 AC：AC-13 的软件部分（串读、漏读、离线、重放不会错误解绑或双重绑定）
> 依赖切片：S3（UHF 凭证 = EPC）、S6（在桌登记）、S8a（异常中心） · 规则来源：[rfid.md](../../iot/rfid.md) §3、SPEC §10、architecture overview §2（IoT 只能经资产模块的在桌登记影响业务）
> 路线：IoT 轨道 I0「模拟输入」，同时把 I2「影子模式」的软件部分做掉（只给建议、不绑定）。I1 两桌实测、I3 可信自动绑定、I5 货架、IOT-06 实验标注与回放、IOT-08 智能货架都不在本切片。推断阈值没有实测依据，全部是可配置占位（open-questions 120 起）。

## 1. 目标

- 后端能接收网关上报的 UHF 观测（设备、天线端口、EPC、RSSI、读到时刻），去重入库，按天线端口映射到区域（桌位 / 货架），用规则 + 状态机推断每个标签所在区域。
- 推断出"某盒稳定在一张已开台的桌上，但系统里没有登记在这张桌"时，生成一条**建议**；店长 / 店员在后台人工核验后才登记在桌（走 GAM 的在桌登记接口），或忽略。系统永远不会因为 RFID 自动登记、改桌、解绑或归位。
- 设备长时间没有心跳或观测 → 打开异常"设备离线"，恢复后自动关闭；设备离线不改任何业务状态。
- 提供模拟网关脚本，在没有硬件时按场景（放上桌、串读、漏读、移走、重放、离线）生成观测，用于开发、演示和测试。

## 2. 非目标

- 真实读写器协议、真实网关程序（I1 由接手方按选定硬件实现，接口沿用本切片的上报接口）。
- 自动绑定（I3）、货架库存与错放（I5 / IOT-08）、实验标注与回放统计（IOT-06）、RFID 异常自动诊断（IOT-09 ？）。
- MQTT：I0 用 HTTPS 上报，见 ADR 0009。

## 3. 档案（IOT-01，后台 M-14「设备」，`iot.manage`）

- **设备**（读写器 / 网关）：编号（DEV-R001 格式，建后不改）、名称、启用 / 停用、上报密钥（建时生成，只显示一次，存哈希；可重置）、最后心跳时刻、最后观测时刻。
- **区域**：编号（如 Z-T001）、名称、类型 TABLE（关联一张桌）/ SHELF（关联一个货架层，只存档不推断，留给 I5）/ OTHER。
- **天线端口**：设备 + 端口号（1~16）→ 区域；一个端口只对应一个区域，一个区域可以有多个端口。
- **标签**：EPC 与库存的对应沿用 GAM 的 UHF 凭证（S-06 / M-05 发放），IOT 不另存。读到未登记的 EPC 只计数（"未知标签"），不入推断。
- 档案修改写审计；停用设备的上报被拒绝（403）。

## 4. 上报与观测（IOT-02 / 03）

- `POST /iot/ingest`：请求头 `X-Device-Key`；正文 `{batch_id, sent_at, observations: [{port, epc, rssi, read_at}]}`，一批最多 500 条。
  - 幂等：同一设备同一 `batch_id` 重复上报返回第一次的结果，不重复入库（重放安全）。
  - 校验：EPC 规范化（同 GAM），RSSI 为 -100~0 的整数 dBm；`read_at` 比服务器时间晚 60 秒以上或早 24 小时以上的整条丢弃并计数（时钟异常）；未配置的端口丢弃并计数。
  - 返回：接收、丢弃（分原因）、未知标签数。
- `POST /iot/heartbeat`：同样的密钥；更新最后心跳。
- 原始观测保存 30 天（可配置），之后由定时任务删除；不做聚合存储（I1 实测后再定）。

## 5. 区域推断（IOT-04，配置 `iot.settings`，全部是占位默认值）

对每个已登记的标签维护一个状态：UNKNOWN / CANDIDATE / CONFIRMED / MISSING / UNCERTAIN，以及候选区域、确认区域、状态开始时刻。

| 参数 | 默认 | 含义 |
|---|---|---|
| window_seconds | 10 | 统计窗口：最近这段时间的观测 |
| min_reads | 3 | 一个区域在窗口内至少读到几次才算"读到" |
| rssi_margin | 6 | 最强区域的平均 RSSI 比第二强至少高多少 dB，才算有明确候选；否则 UNCERTAIN |
| confirm_seconds | 20 | 候选连续保持多久转为 CONFIRMED |
| missing_seconds | 60 | 多久没读到转为 MISSING |

- 每批观测入库后，对这批涉及的标签重新计算；定时任务每分钟检查 MISSING。
- 规则：窗口内没有区域"读到" → 保持原状态（直到满 missing_seconds 转 MISSING）；只有一个区域读到，或最强比第二强高出 rssi_margin → 该区域为候选（与上次候选不同则重新计时，状态 CANDIDATE）；候选保持满 confirm_seconds → CONFIRMED；读到多个区域且差距不够 → UNCERTAIN（保留上次确认区域）。
- 状态只是**观测**，与业务状态分开：CONFIRMED、MISSING、UNCERTAIN 都不改在桌记录、库存状态、计费（rfid.md §3"不自动解绑"）。
- 只推断 TABLE 区域；SHELF / OTHER 区域的观测入库但不产生建议。

## 6. 影子模式与人工核验（IOT-05，`iot.settings.binding_mode` = OFF / SHADOW，默认 SHADOW）

- 标签 CONFIRMED 在某张桌的区域，且：这张桌有未关闭的桌位会话、这盒库存可以登记（在架或在别的桌）、它当前没有登记在这张桌 → 生成一条建议（OPEN）。同一盒同时只有一条 OPEN 建议（数据库约束）；建议的桌变了就把旧的标为 EXPIRED 再生成新的。
- 建议在以下情况自动过期（EXPIRED）：这盒已经登记在这张桌（别人手工登记了）、桌位会话关闭、标签离开（MISSING 或确认到别的区域）、超过 30 分钟未处理。
- 后台 M-14「建议」列表：作品、库存编号、建议的桌、确认时刻、证据（窗口内各区域的读到次数和平均 RSSI）；操作：
  - **登记**（`gam.placement.manage`）：调用 GAM 在桌登记（和手工登记同一个接口、同样的校验），成功后建议 ACCEPTED，审计 `iot.suggestion.accept` 记下建议与登记的对应；GAM 拒绝（桌没开台、库存不可登记等）时返回原错误，建议保持 OPEN。
  - **忽略**（填原因，可选"误读"）：DISMISSED。
- mode = OFF 时不生成建议（推断照常，用于观察）。
- 影子模式统计（用于决定能不能进 I3）：区间内建议数、登记数、忽略数（其中"误读"数）、过期数；登记率 = 登记 ÷（登记 + 忽略）。

## 7. 设备健康（IOT-07）

- 设备在 `offline_seconds`（默认 120，`iot.settings.offline_seconds`）内没有心跳也没有观测 → 发事件 `DEVICE_OFFLINE`，OPS 打开异常"设备离线"（ref = 设备）；之后收到心跳或观测 → 发 `DEVICE_ONLINE`，OPS 自动关闭。定时任务每分钟检查。
- 停用的设备不检查。设备离线期间推断不动（没有新观测就不会产生建议；标签会按 missing_seconds 变 MISSING，但 MISSING 不影响业务）。

## 8. 模拟网关（IOT-02 模拟）

- `scripts/iot-sim.py`（只用标准库）：每秒上报一批，参数 `--base`、`--key`、`--epc`（可多个）、`--port`、`--neighbor`、`--crosstalk`、`--seconds`、`--heartbeat-only`；组合出的场景：
  - 稳定放在某桌：`--port 1 --neighbor 2`（相邻端口弱读）。
  - 串读：加 `--crosstalk`（两个端口强度接近，UNCERTAIN，不产生建议）。
  - 拿走：脚本停止后满 `missing_seconds` 转 MISSING。
  - 离线：脚本停止后满 `offline_seconds` 由定时任务判离线；`--heartbeat-only` 只发心跳。
- 重放、时钟异常、未知标签由测试覆盖；测试用同样的场景生成器（`app/iot/sim.py`），不经过网络。

## 9. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/iot/ingest` · `/iot/heartbeat` | 设备密钥 | §4 |
| GET · POST | `/iot/devices` | 看：`iot.view`；改：`iot.manage` | 设备列表（含在线状态）、新建（返回一次性密钥） |
| PUT | `/iot/devices/{id}` | `iot.manage` | 名称、启用停用 |
| POST | `/iot/devices/{id}/rotate-key` | `iot.manage` | 重置密钥（返回一次性密钥） |
| GET · POST | `/iot/zones` | 同上 | 区域 |
| PUT | `/iot/zones/{id}` | `iot.manage` | |
| PUT | `/iot/devices/{id}/ports` | `iot.manage` | 整体替换该设备的端口映射 |
| GET | `/iot/tags` | `iot.view` | 标签推断状态（作品、库存、状态、区域、最后读到） |
| GET | `/iot/suggestions?status=` | `iot.view` | 建议列表 |
| POST | `/iot/suggestions/{id}/accept` · `/dismiss` | `gam.placement.manage` · `iot.view` | §6 |
| GET · PUT | `/iot/settings` | 看 `iot.view`；改 `plt.config.manage` | 推断、影子模式、健康的参数 |
| GET | `/iot/shadow-stats?start=&end=` | `iot.view` | §6 统计 |

- `iot.view` 店长、店员默认都有（看建议、处理建议）；`iot.manage` 只有店长。
- 写接口（除上报外）要幂等键。错误：`IOT_DEVICE_KEY`（401 密钥不对）、`IOT_DEVICE_DISABLED`（403）、`IOT_BATCH_TOO_LARGE`（422）、`IOT_PORT_ZONE`（端口重复或区域不存在）、`IOT_SUGGESTION_CLOSED`（409 已处理或过期）。

## 10. 验收用例

| ID | 用例 | 期望 | AC |
|---|---|---|---|
| I0-AC-01 | 档案：建设备（密钥只返回一次）、区域、端口映射；停用设备上报；错误密钥 | 成功；403；401 | — |
| I0-AC-02 | 上报：正常一批；同一 batch 重放 3 次；未配置端口、时钟异常、未知标签 | 只入库一次；分原因计数；未知标签不推断 | AC-13（重放） |
| I0-AC-03 | 推断：稳定读到 → CANDIDATE → 满 20 秒 CONFIRMED；两端口强度接近 → UNCERTAIN；60 秒没读到 → MISSING | 状态正确；任何状态变化都不改在桌记录、库存状态 | AC-13（串读、漏读） |
| I0-AC-04 | 影子模式：CONFIRMED 在已开台的桌且没登记 → 一条建议；重复推断不重复生成；手工登记后建议过期；未开台的桌不生成；mode=OFF 不生成 | 如期 | AC-13（不双重绑定） |
| I0-AC-05 | 处理建议：登记 → 盒子在桌、建议 ACCEPTED；再处理 409；忽略（误读）；店员没有 `gam.placement.manage` 时登记 403 | 如期；统计数字正确 | — |
| I0-AC-06 | 健康：超时 → DEVICE_OFFLINE 异常一条；恢复上报 → 异常自动关闭；离线期间在桌记录不变 | 如期 | AC-13（离线） |

## 11. 审计、隐私与保留

- 档案、设置修改，建议的登记和忽略写审计；上报不写审计（量大），只记设备最后上报时刻。
- 观测数据不含个人资料；原始观测保留 30 天；建议和推断状态长期保留（数据量小）。
