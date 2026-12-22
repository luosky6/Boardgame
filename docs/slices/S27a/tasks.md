# S27a 门店助手：agent 引擎与只读工具 — 任务（tasks）

> 更新：2026-12-22 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 进度：规格已冻结，方案已写好（Agent 自审），尚未开始实现。
- 已定决定：自写薄循环（ADR 0014）；RUL 费用通过注入的 `Budget` 记进 AGT 账本；对话历史放 AGT 自己的 `agt_message`；小程序只调 `/agt/turns`；不做流式。
- 踩过的坑：无。
- 未提交改动：无。
- 阻塞：无。真实模型测试暂停，全部用模拟实现。

## 任务清单

- [ ] T01 迁移：`agt` schema 五张表、部分唯一索引、账本只追加触发器；`rul.qa_daily_cost` 迁入账本后删表 —— 完成标准：迁移能执行、能回滚，旧费用数据核对一致 · AC-12
- [ ] T02 AGT 设置、身份类别、费用账本（预留、结算、释放，三个上限）；RUL 改用注入的 `Budget` —— 完成标准：`test_budget.py` 通过，`/rul/ask` 原有测试全过 · AC-07、08、12
- [ ] T03 模型适配器：内部消息结构、mock 脚本、DeepSeek 函数调用 —— 完成标准：单元测试通过（DeepSeek 只测格式转换，不联网）
- [ ] T04 工具注册表和第一批工具，模型视图的个人信息过滤 —— 完成标准：`test_tools.py` 通过 · AC-04、05、09、13、14
- [ ] T05 分流和循环、运行记录、`agt_message` —— 完成标准：`test_route.py`、`test_loop.py`、`test_turns.py`、`test_runs.py` 通过 · AC-01、02、03、06、10、11
- [ ] T06 接口、Nginx 超时、`make api` —— 完成标准：接口测试和路由权限检查通过
- [ ] T07 小程序：对话页改调 `/agt/turns`，新增 `AgentAnswer` 和几种卡片，中英日文案 —— 完成标准：浏览器核对在桌顾客、店员、未入桌三种身份
- [ ] T08 后台 M-06："门店助手""运行记录"两页，费用上限从规则问答页移过来 —— 完成标准：浏览器核对，保存写审计
- [ ] T09 冒烟测试加一条自由提问；全量 `make lint`、`make test`、`make weapp`
- [ ] T10 文档：erd、modules、events（如有）、permissions、CHANGELOG、SPEC 路线状态、open-questions

## 计划外改动
- 规格 §5 写"对话历史沿用 RUL 的对话存储"，实现改为 AGT 自己的 `agt_message`：RUL 的对话按桌游版本划分，放不下跨桌游的门店问题。保存范围、保留期、注销删除规则与规则问答相同（plan §2）。
