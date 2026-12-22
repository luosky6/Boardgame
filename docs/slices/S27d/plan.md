# S27d 门店助手：店长工作台 — 方案（plan）

> 状态：自审通过 · 更新：2026-12-22 · 规格：[spec.md](spec.md) · 需求 ID：AGT-08 · 技术方案：[ADR 0014](../../architecture/adr/0014-store-assistant-agent-loop.md)

## 1. 总体

- 全部在 AGT 模块里做；其他模块只用公开 service 读（设置、报表、工单、异常、预约、审计），**不调用任何写接口**。改数据仍是卡片 → 用户确认 → 浏览器调用原接口（同 S27b）。
- 单进程（`uvicorn` 一个进程，ADR 0014 复审条件已写明多实例要重做）：一轮在进程里的后台协程跑，实时事件走进程内的发布订阅；每一步完成就写库，页面断开重连从库里补齐。
- 迁移 0058（`agt_workbench`）。新权限点 `agt.workbench`（店长角色自动拥有全部权限点，不用补数据；预设"店员"不给）。

## 2. 数据（schema `agt`）

| 表 | 字段 | 说明 |
|---|---|---|
| `agt_session` | id, store_id, owner_staff_id, title(80), created_at, last_used_at, archived_at, holder(36), held_at | 只有创建者能看（按 owner_staff_id 过滤，店长也不例外）；holder / held_at 是"哪个窗口在用" |
| `agt_entry` | id, session_id, turn_id, seq, kind, data(jsonb), created_at | 会话里的每一条：ASK（提问）、STEP（一次工具调用：工具、参数、返回摘要、耗时、结果）、ANSWER（回答，含未核对的数字）、RESULT（分析结果，给面板画图表）、CARD、LINK（页面入口）、JOB、NOTE（停止、出错）。**保存原文**（spec §5），保存前经过 `scrub` 去掉个人字段。唯一 (session_id, seq) |
| `agt_file` | id, store_id, session_id, owner_staff_id, name, mime, size, path, created_at, expires_at | 文件存在 `AGT_FILE_DIR`（容器里挂卷），库里只有元数据 |
| `agt_job` | id, store_id, session_id, owner_staff_id, kind, status, progress, step_text, params, result, error, attempts, created_at, started_at, heartbeat_at, finished_at, seen_at | 状态 QUEUED / RUNNING / DONE / FAILED / CANCELLED；seen_at 为空且已结束 = 待提醒 |
| `agt_turn` | + session_id | 工作台的轮次；运行记录照旧 |
| `agt_card` | + session_id | 动作新增 CONFIG、PRICING_DRAFT、ASSIGN_TICKET、COMPLETE_TICKET、DISMISS_EXCEPTION |

- 规格 §5 写的是 `agt_message`，但这个表名 S27a 已经用了（顾客和店员的短期对话），所以工作台的消息另起表名 `agt_entry`（计划外改动）。
- 会话、条目、文件保留 180 天（按 last_used_at），`agt.purge` 每天清；店长删除会话时一起删条目和文件，写审计 `agt.session.delete`。

## 3. 一轮（工作台）

接口前缀 `/api/v1/agt/wb`，都要 `agt.workbench`。

| 接口 | 说明 |
|---|---|
| `GET/POST /sessions`，`PATCH /sessions/{id}`（改名、归档），`DELETE /sessions/{id}` | 会话；`GET` 支持 `q`（标题搜索）、`archived` |
| `POST /sessions/{id}/hold` `{window, force}` | 占用会话；别的窗口 45 秒内续过就只读（返回 `mine: false`）；`force` 抢过来 |
| `GET /sessions/{id}/entries?after=` | 会话内容 |
| `POST /sessions/{id}/turns` `{text, window}`（幂等键） | 新建一轮，立刻返回 turn_id，后台协程开跑；不是占用的窗口拒绝 |
| `GET /turns/{id}/events?after=`（SSE） | 先补库里 seq > after 的条目，再推实时事件：`delta`（回答的文字片段）、`step`（工具开始）、`entry`（新条目）、`done` |
| `POST /turns/{id}/stop` | 设停止标记 |
| `GET /usage` | 今天的费用（本人） |

- 复用 S27a 的循环：把 `_agent` 拆出 `run_loop`，参数加"限制"和"事件回调"。工作台的限制：20 步、300 秒（`AgtSettings.wb_steps / wb_seconds`），**店长不设每轮费用上限**（其他角色用本身的每轮上限），每日上限照 S27a（店长不设）。
- 上下文：本会话最近 10 轮的提问和回答原文；实时数据照规则 1 要求重新调用工具。
- 流式：适配层 `step(..., on_text=)`；DeepSeek 用 `stream=True` + `stream_options.include_usage`，累积 `tool_calls` 片段；模拟模型把文字切成几段推。
- 停止：每次调用模型、每次调用工具之前检查标记；模型正在输出时直接取消（按预留结算，同超时）。已写的条目和卡片保留，追加 NOTE"已停止"。
- 关掉页面：协程不依赖连接，照常跑完并写库。进程重启时还在跑的轮由 `agt.sweep` 标为失败（S27a 已有）。
- **数字核对**（spec §7）：回答里的数字逐个在本轮工具结果里找（含分转元、比率转百分数），找不到的记进 ANSWER 的 `unverified`，界面标"有 N 个数字在报表里找不到，以报表为准"。日期、时间、10 以下的整数不查。

## 4. 工具（工作台另加）

`Tool` 加 `workbench: bool`，只在工作台交给模型。权限点和原页面一致。

| 工具 | 权限点 | 说明 |
|---|---|---|
| `read_config(target)` | 各设置原接口的权限 | target：`agt`（助手设置）、`rul`（规则助手）、`rul.basic`（基础查询）、`rsv`（预约）、`ops`（运营）。返回当前值和字段说明 |
| `propose_config(target, changes)` | 同上 | 合并后用原 schema 校验；卡片 CONFIG：改了哪些字段、改前改后；params 存改前和改后的完整设置 |
| `read_pricing` / `propose_pricing_draft(name, config)` | `txn.pricing.manage` | 卡片 PRICING_DRAFT：**只新建草稿版本**，发布仍在价格版本页 |
| `list_reservations(day)` | `rsv.manage` | 某天的预约和拼团（人数、时间、状态；不含联系人） |
| `list_exceptions` | `ops.exception.handle` | 未关闭的异常 |
| `audit_log(days, action)` | `plt.audit.view` | 最近的审计记录（动作、对象、时间、操作人角色；不含改前改后原文） |
| `propose_assign_ticket(table, staff, type)` | `ops.ticket.assign` | 店员显示名交给模型（店内员工，不是顾客信息） |
| `propose_complete_ticket(table, type)` | `ops.ticket.handle` | |
| `propose_dismiss_exception(exception, reason)` | `ops.exception.handle` | 原因必填 |
| `open_page(page)` | — | 不提供的操作（退款、改价、免单、储值、权限、删除、导出）给后台页面入口；页面只能从白名单选 |
| `start_job(kind, month)` | `dat.report.view` | 示例任务"生成某月经营小结" |
| `list_files` | — | 本会话上传的文件（名字、类型、大小）；本切片不读内容（S27e 起） |

- S27a~c 店员、店长的工具全部可用（分析、桌况、工单、归位、领取等）。
- 卡片有效期 30 分钟（`wb_card_minutes`），一轮最多 5 张（`wb_turn_cards`）。
- 确认 CONFIG 卡片时，后端再读一次当前设置，和卡片里的"改前"不一致就返回 409 `AGT_CARD_STALE`（原接口没有版本号，由这里保证不覆盖别人的改动，AC-05）；一致才交还"改后"，浏览器带幂等键 = 卡片编号、请求编号 `agtcard-卡片编号` 调用原保存接口，原接口写审计。
- 提示词另加：改配置用 propose_config、价格只能存草稿、不提供的操作用 open_page、回答可到 600 字、可以用简单表格。

## 5. 后台任务

- `agt_job` + 进程内执行器：新建时如果运行中的少于 2 个就立刻起协程，否则排队；`agt.jobs` 定时任务每分钟：心跳超过 2 分钟的 RUNNING 视为进程重启过 → 重新排队（attempts + 1，满 3 次标失败）；超过 30 分钟的标失败；排队的补起。
- 任务只在最后一步写结果（一次事务），重试不会留下一半的数据（AC-09）。
- 示例任务 `MONTH_SUMMARY`：依次取店铺状况、运营报表、渠道报表、采购建议（4 步，每步更新进度），结果是一份结构化小结（不调用模型，免费）。
- 接口：`GET /jobs`、`POST /jobs/{id}/retry`、`POST /jobs/{id}/cancel`、`POST /jobs/{id}/seen`。页面每 10 秒取一次 `GET /jobs`，有完成未看的就提醒。

## 6. 文件

- `POST /sessions/{id}/files`（multipart），单个 ≤ 50 MB（`wb_file_mb`），类型限 jpg/png/webp/pdf/xlsx/xls/csv；按扩展名和文件头判断。存为 `AGT_FILE_DIR/<store>/<file id>`，原名只存在库里。
- `GET /files/{id}`（本人下载）、`DELETE /files/{id}`。
- 容器：`infra/docker-compose.yml` 给后端加卷 `agt-files`。

## 7. 前端（店长后台）

- 新路由 `/admin/agent`，不套后台框架（整页）；顶栏加"助手工作台"按钮（有 `agt.workbench` 才显示），新标签页打开。
- 布局按定稿（`.ui-final/s27d/final.html`）：浅色会话栏、对话为主、右上"面板"按钮（记在 localStorage），面板分结果 / 待办 / 任务与文件。面板收起时内容在对话里，打开时对话里只留条目。
- 实时：`fetch` 读 SSE（要带登录头，不能用 EventSource），断开后带 `after` 重连。
- 结果渲染：店铺状况画指标块 + 每天人次柱状图（纯 SVG，不加图表库）；其他报表画表格。
- 卡片：CONFIG 显示改前改后；确认 → `POST /agt/cards/{id}/confirm` → 调原接口 → 上报结果；`AGT_CARD_STALE` 显示"设置已被改过，重新生成"。
- 文字里的简单表格和加粗用一个很小的渲染函数（只认 `|` 表格、`**`、列表），不引第三方库、不插 HTML。

## 8. 测试

- 后端 `tests/agt/test_workbench.py`：AC-01~12（AC-01 的"新标签页"由前端核对），模拟模型；SSE 用 httpx 流式读。
- 前端：纯函数单元测试（SSE 解析、表格渲染、条目分组）；浏览器核对两种面板状态、停止、确认卡片。
- 真实模型小测：店长 5~6 个问题（分析追问、改配置、退款拒绝），硬上限 0.2 元。
