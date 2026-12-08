# 编码 Agent 协作架构

> 状态：草稿 · 更新：2026-12-08 · 关联：全部切片的开发流程、前端验收（§7） · SPEC §14（开发管线）· 角色定义见 `.claude/agents/`

一个主 agent 负责协调和验收，各职责的 subagent 在自己的上下文里干活。目标有三个：
- 上下文隔离：每个 agent 只读自己任务需要的文件。
- 职责分离：写代码的人不给自己验收。
- 控制费用：按任务难度选模型。

## 1. 角色

| 角色 | 定义文件 | 默认模型 | 能写 | 职责 |
|---|---|---|---|---|
| 主 agent（协调者） | 会话本身 | Opus | 全部 | 和用户确认需求与业务规则；拆任务、派任务、合并结果；按 DoD 验收；提交、推送、看 CI |
| 切片规划 `slice-planner` | `slice-planner.md` | Opus | `docs/slices/` | 根据 SPEC 和 `docs/domain/` 起草 spec / plan / tasks。业务规则空白不自己定，列进"待确认" |
| 后端开发 `backend-dev` | `backend-dev.md` | Sonnet | `backend/`、`packages/api-client/` | 一个模块内的模型、迁移、service、路由和 pytest；接口改了就跑 `make api` |
| 前端开发 `frontend-dev` | `frontend-dev.md` | Sonnet | `apps/`、`packages/`（api-client 除外） | 小程序和后台页面、组件、前端测试 |
| 验收测试 `test-author` | `test-author.md` | Sonnet | `backend/tests/`、`apps/*/test/`、`tests/` | 先于实现，把 AC 写成测试（预期是红的）；不看实现代码 |
| 审查 `reviewer` | `reviewer.md` | Sonnet；资金、计费、并发相关升 Opus | 只读 | 对照硬性规则和 spec 审查 diff，输出分级问题清单 |
| 界面核验 `ui-checker` | `ui-checker.md` | Sonnet | 只读（可截图） | 在浏览器里走 spec 里的界面流程，对照 UI 定稿，报告差异和截图位置 |
| 运行与日志 `runner` | `runner.md` | Haiku | 只读 | 跑 `make lint`、`make test`、`make smoke`、查 CI，把长日志压缩成失败摘要 |
| 文档同步 `doc-keeper` | `doc-keeper.md` | Haiku | `docs/`、`SPEC.md`、`CHANGELOG.md` | 勾选 tasks、更新路线表、CHANGELOG、erd / events 里的机械性改动 |
| 代码检索 | 内置 `Explore` | Haiku | 只读 | "X 在哪儿实现 / 谁调用 Y"这类查找，只回结论 |

**几条约束**：
- subagent 不能再派 subagent，也不能直接对话。协作全部经过主 agent（见 §3）。
- 能写的目录是约定，不是硬隔离。主 agent 派任务时写明文件范围，验收时用 `git diff --stat` 核对有没有越界。

## 2. 模型选择

| 级别 | 用于 | 例子 |
|---|---|---|
| Haiku | 机械、只读、可核对的事 | 跑命令和摘要日志、勾选 tasks、改 CHANGELOG、找文件 |
| Sonnet（默认） | 边界清楚的实现和检查 | 单模块接口、页面、按 AC 写测试、常规审查、界面走查 |
| Opus | 跨模块设计、规则推理、高风险代码 | 规划切片；计费 / 资金 / 冲正 / 幂等 / 并发锁；跨模块事件设计；Sonnet 两次没做对的任务 |

**升级规则**：
- 派任务时可以用 Agent 的 `model` 参数临时覆盖默认模型。
- 下列情况改用 Opus 重派：
  - 涉及硬性规则 2~5（计费、金额、资金流水、事务幂等）；
  - 同一任务失败两次；
  - subagent 报告"不确定"超过一项。
- 反过来，纯改文案、改样式、改一处常量之类的小事，主 agent 自己做，不派人。

## 3. 协作方式

### 3.1 任务单（主 agent → subagent）

subagent 不会看到主会话的上下文，任务单必须能独立看懂，并且只给需要的东西：

```
任务：<切片>-T<编号> <一句话>
要读：<具体文件，最多 5 个；只给到 §节>
可改：<目录或文件清单>
不可改：<明确排除的，例如 packages/api-client 由后端负责>
验收：<AC 编号和判定方式，例如"pytest backend/tests/ses/test_x.py 全绿">
约束：<本任务相关的硬性规则条号>
已知：<前序 agent 的结论摘要，不贴原始日志>
```

### 3.2 回执（subagent → 主 agent）

每个 subagent 最后都按同一格式回报（定义文件里写了模板），主 agent 只读回执，不读过程：

```
结果：完成 / 部分完成 / 受阻
改动：<文件列表>
验证：<跑了什么命令，结果如何（通过数 / 失败数）>
偏差：<和任务单不一致的地方及原因>
待定：<规格没覆盖、需要用户决定的问题>
```

### 3.3 衔接

- **契约先行**：`backend-dev` 先把 schema 和路由签名落地并跑 `make api`，生成的类型就是前后端之间的契约。之后前端和后端剩余部分才并行。
- **测试和实现分开**：`test-author` 只看 spec 和接口契约写测试，`backend-dev` / `frontend-dev` 让测试变绿。同一个人写测试又写实现，容易让测试迁就实现。
- **返工找原来的人**：审查或核验发现问题时，用 `SendMessage` 发回原来那个 subagent（它还记得上下文），不另开新的。
- **并行上限 3 个**，而且只并行互不依赖、文件不重叠的任务。可能改到同一批文件时，给后派的那个加 `isolation: "worktree"`，或者干脆串行。

## 4. 一个切片的标准流程

```mermaid
flowchart TD
  U[用户提需求] --> M1[主 agent：确认范围、业务规则]
  M1 --> P[slice-planner：起草 spec / plan / tasks]
  P --> M2[主 agent：自审、冻结；待定项记 open-questions 或问用户]
  M2 --> B1[backend-dev：schema + 路由签名 + make api]
  B1 --> T[test-author：AC 测试（红）]
  B1 --> B2[backend-dev：实现]
  B1 --> F[frontend-dev：页面]
  T --> R1[runner：lint + test]
  B2 --> R1
  F --> R1
  R1 -->|失败| X[发回原 agent 修]
  X --> R1
  R1 -->|通过| RV[reviewer：审 diff]
  RV --> UI[ui-checker：走界面流程]
  RV -->|有问题| X
  UI -->|有前端可改| X
  UI --> D[doc-keeper：tasks / 路线表 / CHANGELOG]
  D --> A[主 agent：DoD 验收、提交、推送、runner 看 CI]
```

小改动（一两个文件、没有新业务规则）不走全流程：主 agent 直接改，派 `runner` 跑检查，自己验收。

## 5. 主 agent 的验收

主 agent 不重做 subagent 的工作，但下列证据要自己拿到，不能只信回执：

1. `git diff --stat`：改动的文件都在任务单允许的范围内。
2. `make lint` 和相关测试的**退出码**。主 agent 自己跑；输出长的话交给 `runner` 摘要。
3. 每个 AC 都能对上至少一个测试（看测试名或注释里的 AC 编号）。
4. `reviewer` 的问题清单里没有未处理的"必须改"。
5. 有界面改动时，按 §7 逐页对照定稿，"前端可改"一类为 0。
6. 对照 CLAUDE.md 的 DoD 逐项勾。

## 6. 控制费用

- 任务单只给文件和节号，不让 subagent 自己"先读一遍 docs"。
- 长日志一律交给 Haiku 的 `runner` 压缩，主 agent 只看摘要。
- `reviewer` 只审 diff 和它直接引用的文件，不审整个仓库。
- 查找类的问题优先用 `Explore`（Haiku），不要让 Sonnet / Opus 开发者自己大范围搜索。
- 返工用 `SendMessage` 续接原来的 subagent，不要冷启动一个新的。
- 主 agent 的对话变长后，把已经定下的结论写进 tasks.md 的"计划外改动"或 open-questions。不要让结论只存在于对话里。

## 7. 前端验收：逐页对照 UI 定稿

凡是改了界面的任务，验收都要把**涉及的每一页**和定稿逐项对照；只要有不匹配，就发回去重做，直到对上为止。要整体验收时（切片收尾、用户要求），对照定稿里的**全部页面**。

### 7.1 定稿从哪儿来

- 定稿在设计画布「桌游店 UI 视觉方向」里：
  - `FinalCustomer`：顾客端 11 页；
  - `FinalStaff`：店员端 19 页；
  - `FinalAdmin`：后台 3 页；
  - S16 补充的 8 张：`C02Arrivals`、`C03Rating`、`C03Upcoming`、`AllGames`、`RatePrompt`、`Upcoming`、`AdminArrival`、`AdminShowcase`。
- subagent 读不到画布，所以每轮验收前由主 agent 把这些文件拉到仓库根目录的 `.ui-final/`。这个目录不提交，已写进 `.gitignore`。
- `preview_start ui-final` 在 http://localhost:8766/ 上提供这些文件，ui-checker 可以在浏览器里打开看渲染效果。也可以直接读 HTML：每页是一段带"`<页面编号> · <页面名>`"标题的块，样式全是行内的，数值可以直接读出来。
- 定稿里有、但用户后来另做决定的地方，以用户决定为准，并且必须在 `docs/ui/final-gaps.md` 里有记录（例如 C-02 改为桌游库首页）。

### 7.2 每页对照什么

ui-checker 按页输出对照表，每一页都要逐项给结论：

| 维度 | 怎么查 |
|---|---|
| 结构 | 区块有没有、顺序对不对；页头、底栏、悬浮按钮有没有 |
| 文案 | 标题、标签、按钮、空状态文字逐字对照 |
| 组件形态 | 卡片、胶囊、宫格、列表、弹层的形态和数量 |
| 数值样式 | 对照定稿行内样式里的颜色、字号、字重、圆角、间距、尺寸，和页面上 `getComputedStyle` 量到的值。定稿按 390 宽的手机画，页面按 375~390 宽检查；同一个设计令牌的允许 ±1px |
| 状态 | 定稿画了的状态（选中、空、超员、结账中等）逐个造出来看 |
| 交互 | 点了之后去哪一页、弹出什么，和定稿标注一致 |

### 7.3 结论分类

每一处不匹配都必须归到下面一类，不能写"基本一致"：

| 类别 | 含义 | 去向 |
|---|---|---|
| 前端可改 | 只改前端就能对上 | 发回 frontend-dev 重做 |
| 缺接口字段 | 需要后端补字段或口径 | 派 backend-dev 补；涉及新口径时先问用户 |
| 需用户决定 | 定稿和规格冲突，或者改了会改变业务含义 | 问用户；没决定前记进 `final-gaps.md` |
| 已决定保留 | 用户已经决定不按定稿做 | 必须能在 `final-gaps.md` 里找到对应记录，找不到就按"需用户决定"处理 |

### 7.4 返工循环

```mermaid
flowchart LR
  C[ui-checker 逐页对照] -->|有前端可改| F[SendMessage 发回原 frontend-dev]
  F --> R[runner：lint + 前端测试]
  R --> C
  C -->|只剩其他三类| G[主 agent 更新 final-gaps.md，问用户]
  C -->|全部对上| OK[通过]
```

- 同一页返工 3 轮还对不上，就把这一页改派给 Opus 的 frontend-dev，并把前几轮的对照表附上。
- 复查只查上一轮不匹配的项，再加上这轮改动可能波及的页面（共用组件、全局样式），不用每次全量重跑。只有切片收尾时才全量跑一遍。
- 主 agent 抽查：每轮至少挑一页，自己打开定稿和页面看一眼，确认 ui-checker 的结论可信。
- 通过的标准：涉及的页面里，"前端可改"一类为 0，其余三类都已经记进 `final-gaps.md`。
