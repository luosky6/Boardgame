# S27a 门店助手：agent 引擎与只读工具 — 方案（plan）

> 状态：草稿（Agent 自审） · 更新：2026-12-22 · 规格：[spec.md](spec.md)（已冻结） · 任务：[tasks.md](tasks.md)
> 技术方案依据：[ADR 0014](../../architecture/adr/0014-store-assistant-agent-loop.md)

## 1. 涉及模块

| 模块 | 改动内容 | 对外新增的接口 / 事件 |
|---|---|---|
| AGT（新） | 分流、循环、工具注册表、模型适配器、费用账本、运行记录、设置 | `/api/v1/agt/*`；service：`budget_for(principal)`（给 RUL 用的费用账本实现） |
| RUL | 规则问答的费用改为通过注入的 `Budget` 记账；删除 `qa_daily_cost`；`daily_budget_micro` 移到 AGT 设置；新增给工具用的公开函数 | service：`ask_as_tool(...)`、`Budget` 协议、`set_budget_provider(...)`；基础查询函数改为可被直接调用 |
| SES、RSV、MBR、GAM、OPS | 不改表；只确认工具要用的查询都在各自的 `service` 包里公开 | 若缺少，只新增只读 service 函数 |
| PLT | 不改；用现有的配置、审计、幂等、事件 | — |

依赖方向：AGT → RUL、SES、RSV、MBR、GAM、OPS、STR、TXN、IAM、PLT；没有模块依赖 AGT。

**RUL 怎么把费用记到 AGT 的账本里，又不依赖 AGT**：RUL 定义 `Budget` 协议（预留、结算）和 `set_budget_provider`。AGT 在启动时把自己的实现注册进去（与 `rul/hooks.py` 订阅事件的方式相同，`main.py` 导入 `app.agt.hooks`）。这样无论从 `/rul/ask` 还是从助手的循环问规则，费用都只进 AGT 的一个账本（S27a-AC-12）。没有注册时（离线评测命令）不预留费用，评测命令本来就只统计、不扣额度。

## 2. 数据库

迁移 `20261222_agt_init.py`（schema `agt`），另有 `20261222_rul_drop_daily_cost.py`：

| 表 | 字段要点 | 约束 |
|---|---|---|
| `agt_turn` | `id`、`store_id`、`subject_kind`（VISITOR / SEATED / STAFF / MANAGER）、`subject_key`（用户编号或访客编号的哈希，不存原值）、`business_day`、`route`（BASIC / RULE / AGENT / LIST）、`status`（RUNNING / DONE / STOPPED / FAILED）、`stop_reason`、`steps`、`tokens_*`、`cost_micro`、`started_at`、`finished_at`、`idempotency_key` | **部分唯一索引 `(store_id, subject_key) WHERE status='RUNNING'`**：同一人同时只能有一轮（规格 §7）；`(subject_key, idempotency_key)` 唯一 |
| `agt_step` | `turn_id`、`seq`、`kind`（MODEL / TOOL）、`tool`、`outcome`（OK / DENIED / INVALID / ERROR）、`reason_code`、`duration_ms`、`cost_micro` | 不存参数和结果原文 |
| `agt_cost_ledger` | `id`、`store_id`、`business_day`、`subject_kind`、`subject_key`、`entry`（RESERVE / SETTLE / RELEASE）、`amount_micro`、`ref_type`（AGT_STEP / RUL_MESSAGE）、`ref_id`、`created_at` | 只追加；数据库触发器禁止 UPDATE / DELETE（与 ADR 0011 的资金表同样做法）；`(ref_type, ref_id, entry)` 唯一，同一次调用不会重复记账 |
| `agt_daily_cost` | `(store_id, business_day, subject_kind, subject_key)` 主键；`reserved_micro`、`settled_micro` | 汇总行，检查上限时 `FOR UPDATE` 锁住，保证并发不超限；另有 `subject_key='*'` 的全店行（不含店长） |
| `agt_message` | 本人的门店助手对话：`user_id`、`question`（已去掉个人信息）、`answer_text`、`cards`（JSON）、`created_at` | 只给能自由提问的已登录用户存；保留期与规则问答相同（90 天）；用户注销时删除 |

- 规格 §5 写"对话历史沿用 RUL 的对话存储"。RUL 的对话按桌游版本划分，放不下跨桌游的门店问题，所以改为 AGT 自己的 `agt_message`，**保存范围、保留期和注销删除规则与规则问答完全一样**（rules-assistant §8）。这是实现层面的调整，不改变规格的意图，记入 tasks 的"计划外改动"。
- `rul.qa_daily_cost` 的历史数据按天汇总写入 `agt_cost_ledger`（`entry=SETTLE`、`ref_type=RUL_MIGRATED`）和 `agt_daily_cost`，之后删表。`qa_message` 上的 `reserved_micro`、`cost_micro` 保留，作为单条记录的费用。
- 同步更新 `docs/architecture/erd.md`、`modules.md`。

## 3. API

| 方法 | 路径 | 调用方 | 权限 | 幂等 | 说明 |
|---|---|---|---|---|---|
| POST | `/api/v1/agt/turns` | C-23、S-18 | 公开（可不登录） | 必须带幂等键 | 一轮提问。先提交鉴权事务、归还连接；返回 `TurnOut` |
| GET | `/api/v1/agt/home` | C-23、S-18 | 公开 | — | 此人能不能自由提问、今天还剩多少额度（只给是否用完，不给金额） |
| GET / PUT | `/api/v1/agt/settings` | 后台 M-06 | `rul.manage` | PUT 带幂等键 | §6 上限、各工具开关、未入桌顾客能否自由提问；写审计 `agt.settings` |
| GET | `/api/v1/agt/runs` | 后台 M-06 | `rul.manage` | — | 按天列出运行记录和费用汇总（按身份类别），不含使用者编号和原文 |

`TurnOut`：`route`（BASIC / RULE / AGENT / LIST / LIMIT）＋对应内容：
- BASIC：S26 的 `BasicOut`（不变）。
- RULE：S24a 的 `RuleMessageOut`（不变）。
- AGENT：`text`（模型写的串联文字）＋`cards`（按顺序的工具结果卡片，每张有 `kind` 和该类的结构化数据；规则卡片就是 `RuleMessageOut`）＋`stopped`（到达上限时的原因代码）。
- LIST：听不懂或不能自由提问时，列出能查的几类。
- LIMIT：额度已用完。

`/rul/ask` 和 `/rul/basic/query` 保留，行为不变（费用改记 AGT 账本）；小程序改为只调 `/agt/turns`。

**Nginx**：`/api/v1/agt/turns` 单独一个 location，`proxy_read_timeout 90s`（默认 60 秒，会比每轮 60 秒的上限先断开）。前端请求超时同样设为 90 秒。

## 4. 分流与循环

**分流**（`agt/service/route.py`，纯函数＋少量查询，有单元测试）：

1. 沿用 S26 的意图识别：明确只问一类基础查询 → BASIC。
2. 句子里同时有两类以上、或有"我的 / 预约 / 积分 / 计时 / 花了多少 / 桌况 / 在哪 / 工单"等门店词 → AGENT（能自由提问时）。
3. 能问规则、且当前有选定的桌游 → RULE（S24a 原流程，不经过循环，AC-03）。规则流程判定为"与规则无关"（`OFF_TOPIC`）、且此人能自由提问时，**接着转 AGENT**；否则照旧显示固定话术。
4. 其余：能自由提问 → AGENT；不能 → LIST（AC-10）。

**循环**（`agt/service/loop.py`）：

```
准备（短事务）：判断身份类别 → 检查开关和每日额度 → 建 agt_turn(RUNNING)（同一人有在跑的一轮就返回 409 AGT_BUSY）
循环（不占数据库连接），总时长用 asyncio.timeout 限制：
  每步调用模型前：短事务里按"最大可能费用"预留（检查本人、全店、单轮三个上限）
  调用模型 → 结算这一步的实际费用
  模型要调用工具：逐个按声明检查权限和参数 → 每个工具用自己的短事务执行 → 结果写成卡片＋给模型的精简结果
  模型直接作答，或到达步数 / 时间 / 费用上限 → 结束
结束（短事务）：写 agt_turn 结果和 agt_step；能自由提问的已登录用户写 agt_message
```

- 交给模型的消息：系统提示（固定，放最前以便命中缓存）、本人最近 3 轮（`agt_message`，只取问题和文字回答）、本轮问题、本轮的工具调用和结果。
- 系统提示要求：只用工具返回的数据；规则问题必须调用规则工具，不能自己回答；规则卡片里的内容不复述、不改写；没有能办理的工具时说明去哪个页面。
- 每轮的费用上限按身份类别（店长另有不设每日上限，但单轮上限和步数、时间照常）。
- 模型出错或超时：按 RUL 现有规则计费（可能已计费的按预留值结算），停止本轮，已有卡片照常返回。

## 5. 工具

工具定义放在 `agt/tools/`，每个工具一个声明：

| 字段 | 含义 |
|---|---|
| `name`、`description` | 给模型看的名字和说明（中文） |
| `args` | Pydantic 模型；转成 JSON Schema 交给模型，执行前用它严格校验（`extra="forbid"`） |
| `audience` | 哪些身份类别能用（SEATED / STAFF / MANAGER / VISITOR） |
| `permission` | 另需的权限点，可以为空 |
| `mutates` | 本切片全部为 False |
| `run(ctx, args)` | 返回 `ToolResult(card, for_model)`：`card` 给界面，`for_model` 给模型 |

第一批（规格 §4）：

| 工具 | 身份 | 调用的 service |
|---|---|---|
| `pick_games`、`free_tables`、`opening_hours`、`prices` | 所有能自由提问的 | RUL 基础查询（S26，原样） |
| `rules_answer` | SEATED、STAFF、MANAGER | RUL `ask_as_tool`（S24a 流程，费用记 AGT） |
| `game_info` | 同上＋VISITOR | GAM 公开查询（简介、人数、时长、难度、在架数） |
| `my_play` | SEATED | SES `my_current`、`my_charges`（金额由后端算，只读） |
| `my_reservations`、`my_points` | 已登录顾客 | RSV `my_reservations`、`my_parties`；MBR `summary` |
| `table_board`、`game_whereabouts` | STAFF、MANAGER | SES `board`；GAM `list_copies` 按作品查位置 |
| `open_tickets`、`to_reshelve` | STAFF（`ops.ticket.handle` / `gam.reshelve`）、MANAGER | OPS `list_tickets`；GAM 待归位 |

- "我的"类工具**不接受任何用户编号参数**，一律用当前登录人（AC-05）。
- 身份类别：没登录或没在桌的顾客 = VISITOR；在桌顾客 = SEATED；店员 = STAFF；`role_code == manager` = MANAGER。
- `for_model` 由每个工具显式构造，只放需要的字段；另有一道统一过滤，去掉 `user_id`、`nickname`、`phone`、`member_no` 等键（AC-14 两道都测）。
- 规则卡片给模型的只有结论一句和"已向用户展示规则回答"，模型无法复述细节（AC-09）。
- 店长在设置里关闭的工具，不进入工具清单，直接请求也拒绝（AC-13）。

## 6. 适配层

`agt/adapters/llm.py`：

- 内部消息结构：`TextBlock`、`ToolCall`、`ToolResult` 三种内容块，按 Anthropic Messages 的组织方式（ADR 0014）。
- `AgentLlm` 协议：`step(system, messages, tools) -> StepReply(blocks, tokens_in, tokens_cached, tokens_out)`。
- `mock`（默认）：按测试排好的脚本返回文字或工具调用；可模拟超时、出错、无限调用工具。
- `deepseek`：OpenAI 兼容接口的函数调用，`httpx` 直连，与 RUL 的适配器一样不加新依赖；关闭思考；密钥 `DEEPSEEK_API_KEY` 只在环境变量里。
- 环境变量 `AGENT_LLM_PROVIDER`（`mock` / `deepseek`），默认 `mock`。dev、test 服务器保持 `mock`。
- 单价放在 `agt.settings`（与 RUL 现有单价同样的默认值）。规则工具仍按 RUL 自己的单价计算，两处单价暂时重复，记入 open-questions。

## 7. 前端

| 终端 | 页面 / 组件 | 说明 |
|---|---|---|
| 小程序 | `components/RulesChat` | 发送统一改调 `/agt/turns`，按 `route` 显示；原来"先基础查询、返回 ASK_RULES 再问规则"的两步改为后端一次完成 |
| 小程序 | `components/AgentAnswer`（新） | AGENT 回答：文字＋依次显示卡片；基础查询卡片复用 `BasicAnswer`，规则卡片复用现有规则气泡；新增"我的计时""我的预约和积分""桌况摘要""桌游位置""待办"几种简单卡片；到达上限时显示原因 |
| 小程序 | 等待提示 | 自由提问可能要几十秒：显示"正在查询…"，60 秒后仍无结果提示稍后再试 |
| 后台 | M-06 桌游助手 | 新增"门店助手"分页（上限、工具开关、未入桌顾客能否自由提问）和"运行记录"分页；"全店每日费用上限"从"规则问答"页移到这里 |

- AGENT 回答本次只留在页面里（与 S26 基础查询相同）；重新打开对话页时只显示规则问答的记录。服务器上的 `agt_message` 只用于给模型带上下文。
- 中、英、日文案同步；`make api` 重新生成类型。

## 8. 测试策略

| 用例 | 测试 |
|---|---|
| AC-01、06 | `tests/agt/test_loop.py`：模拟模型脚本（两个工具后作答、一直调用工具） |
| AC-02、03、10 | `tests/agt/test_route.py`（纯函数）＋`test_turns.py`（调用接口，断言模型调用次数） |
| AC-04、05、13 | `test_tools.py`：身份过滤、参数带别人编号、关闭的工具 |
| AC-07、08 | `test_budget.py`：顾客额度用完不调模型；店长照常 |
| AC-09 | `test_tools.py::test_rules_card_is_verbatim`：与直接走 `/rul/ask` 的结果逐字段比较 |
| AC-11 | `test_runs.py`：记录里没有原文和使用者编号 |
| AC-12 | `test_budget.py::test_one_reserve_one_settle_per_call`：`/rul/ask` 和循环内的规则工具各走一遍，查账本条数；`test_migration` 检查旧数据迁入 |
| AC-14 | `test_tools.py::test_model_view_has_no_personal_fields`：遍历全部工具 |
| 并发 | 同一人并发两轮，第二轮 409；并发预留不超过每日上限 |
| 端到端 | 冒烟测试：在桌顾客发一条两件事的问题（mock 脚本），看到两张卡片 |

## 9. 风险与备选

- **DeepSeek 的函数调用稳定性没测过**：模型测试暂停中，本切片只用模拟实现完成；恢复真实测试需要用户同意（费用上限沿用 ≤0.5 元）。如果真实模型经常乱调工具，备选是把第 2 步分流做得更细，少进循环。
- **分流的关键词会误判**：误判为 RULE 时，规则流程判"与规则无关"后会转 AGENT，只多花一次规则调用；误判为 AGENT 时，模型仍会调用规则工具，回答质量不变，只是多一步。
- **同步请求要等较久**：本切片不做流式；60 秒上限＋Nginx 90 秒。店长工作台（S27d）再上 SSE。
- **单价两处配置**：规则问答和门店助手的模型单价暂时各配一份，S27d 前合并（open-questions）。
- **进程内状态**：本切片的并发控制都在数据库里（唯一索引、行锁），不依赖进程内存。
