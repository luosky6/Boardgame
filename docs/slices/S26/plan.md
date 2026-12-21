# S26 桌游助手：首页入口与基础查询 — 方案（plan）

> 状态：已实现 · 更新：2026-12-21 · 规格：[spec.md](spec.md) · 任务：[tasks.md](tasks.md)

## 1. 后端（RUL）

- `service/intent.py`：意图识别，纯函数。两套词表：`strict` 只认明确指向门店的说法，给能问规则的人用；宽松的只给不能问规则的人用。这样"这张卡多少钱"不会被当成问桌费。
- `service/basic.py`：按类别取数据、按配置过滤。不建表、不写问答记录、不发事件。
- `service/limits.py`：一分钟滑动窗口，记在进程内存。后端是单进程部署，所以够用；多进程部署前要换成共享存储（open-questions 166）。交给规则问答的问题不计入。
- 来源地址取 `X-Forwarded-For` 的最后一个。第一个由客户端填写，可以伪造。如果以后在 Nginx 前面再加一层代理，要同步调整，否则所有人会被算成同一网络。
- TXN 新增公开 service `public_prices`，RUL 新增依赖 TXN；TXN 不依赖 RUL，没有循环。

## 2. 小程序

- `components/RulesChat` 保留一个对话页。能问规则时先查基础查询，返回 `ASK_RULES` 再调规则问答；不能问规则时只有基础查询。基础查询的内容只留在页面里。
- `components/BasicAnswer` 显示各类结果。改条件、换一批就地更新，不新增一问。
- `services/api.ts` 的 `public` 选项：公开接口遇到 401 时清掉失效的令牌再取一次，不跳登录页。

## 3. 后台

- M-06 → 桌游助手分成"规则问答""基础查询"两页。

## 4. 测试对应

| 用例 | 测试 |
|---|---|
| S26-AC-01、13 | `tests/smoke`（没登录打开首页）、`test_basic.py::test_home_without_login` |
| S26-AC-02、03、10 | `test_basic.py::test_visitor_cannot_ask_rules` |
| S26-AC-04、05 | `test_intent.py`、`test_basic.py::test_pick_games`、`test_pick_nothing_says_what_to_relax` |
| S26-AC-06 | `test_basic.py::test_tables_and_hours_match_floor` |
| S26-AC-07、12 | `test_basic.py::test_prices_follow_published_version_and_settings`、`test_topic_off_and_audit` |
| S26-AC-08 | `test_intent.py`、`test_basic.py::test_seated_rule_question_goes_to_rules` |
| S26-AC-09 | `test_basic.py::test_left_table_keeps_basic_only` |
| S26-AC-11 | `test_basic.py::test_limits`、`test_network_ignores_forged_forwarded_for` |
