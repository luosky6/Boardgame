# 主会话交接卡

> 状态：滚动更新 · 更新：2026-12-24 · 关联：全部切片的开发流程 · SPEC §14 · 用法见 [agent-collaboration.md §8.4](../architecture/agent-collaboration.md)

主会话换新时从这里接手：旧会话输入 `/handoff` 更新本卡，新会话输入 `/takeover` 读本卡。只放不属于任何切片的事项；切片内的进度看各切片 `tasks.md` 的状态卡。处理完的条目直接删掉。

## 当前进度

- **S31 规则讲解重新设计与规则库分层**：已合并推送，2026-12-24 部署到 dev；剩发布前正式测试和店内试用，见 [tasks](../slices/S31/tasks.md)。
- **S29 规则助手重构**：剩 T09 删除旧代码，见 [tasks](../slices/S29/tasks.md)。S28a~S28e、S30、S32 等此前的切片都已完成并推送，2026-12-24 一起部署到 dev。
- 下一步候选：S31 发布前正式测试；S33 店员学习讲规（RUL-09，规格未写）；采购录入识别图片和 PDF（用户 2026-12-22 暂不做）。
- **三款规则库已导入 dev 并发布试用**（2026-12-24，用户确认已获授权）：《并购》Renegade 2023 版、《茂林源记》、《方舟动物园》英文 1.2 版，来自 `bg_s31_try`，直接写库，跳过了发布前正式测试这道门槛；规则助手总开关已打开。同时补了 15 款新桌游（《并购》、星杯系列、《狼尔街风云》、《茂林源记》四个扩展）。导入前备份 `backups/boardgame-20261224T111532Z.dump`。test 没有导入。
  - 正式草稿在 `boardgame-db-1` 的临时库 `bg_t07`（停在迁移 0071），备份 `backend/seeds/data/gstone/rules/_eval-s29/t07/bg_t07.dump`，都别删。
  - 新讲解和统一后的用词只写进了 `bg_s31_real`（草稿）和 `bg_s31_try`（已发布，供页面试用）。写进 `bg_t07` 的步骤见 [S31 tasks](../slices/S31/tasks.md) 的"译名"一条；源文件在 `backend/seeds/data/gstone/rules/_lessons/`。以上都不进仓库。
- 没有正在运行的子会话。空闲未归档的两个：[Detect image-only tables in rulebook PDFs](#local_7e3ee45e-770e-40f3-b0b9-0986f6383403)（图片表格修复，已核对并合并，可以归档，worktree 是 `gallant-cannon-1e2b1b`）；[Continue 305F RFID reader experiments](#local_cab993f0-e54c-4bd0-8098-4192d2c9e4cf)（IoT）。

## 服务器（118.25.23.33，登录用户 `ubuntu`）

| 环境 | 目录 | 端口 | 部署到 |
|---|---|---|---|
| dev | `~/boardgame` | 8090 | `f310a4e`（2026-12-24），迁移到 0074；规则助手和门店助手 2026-12-24 接入真实模型（用户自己填的测试密钥），"找规则"的网页搜索仍是 mock；冒烟里的"门店助手"用例按模拟模型写，对 dev 跑会花钱，也可能不过 |
| test | `~/boardgame-test` | 8091 | `2bd5119`（2026-12-17），迁移到 0052 |
| prod | `~/boardgame-prod` | — | 未运行 |

- dev 部署前备份：`backups/boardgame-20261224T094806Z.dump`（迁移 0054）。回滚到上一版用代码 `~/boardgame.rollback-2b9ed6a` 和镜像标签 `2b9ed6a`（`boardgame-backend`、`boardgame-web`），这次跨了迁移 0055~0074，**必须连这份备份一起恢复**。更早的 `~/boardgame.rollback-1012c19`、`~/boardgame.rollback-2bd5119` 和同名镜像标签仍在。
- **test 的每日备份写错了目录**：12-17 换目录后备份容器没有重建，一直写进 `~/boardgame-test.old-202612171012/backups/test/`。修正前**不能删这个旧目录**；修法是在 `~/boardgame-test` 执行 `make compose env=test args="up -d --force-recreate --no-deps backup"`，再把旧目录里 12-17 之后的备份拷过来。dev 已这样修好（2026-12-21），`~/boardgame.old-202612171016` 确认后可删（需用户同意）。
- 磁盘：2026-12-22 清掉全部构建缓存（23 GB，`docker builder prune -a`，用户同意）后为 44%，剩 27 GB；2026-12-24 部署后为 51%，剩 24 GB。
- 手工部署方法：本机没有 rsync，用 `git archive` 打包、scp 上传，在部署目录里原地替换代码，保留 `.env*`、`backups/`、`certs/`（不要整个换目录，否则备份容器仍写旧目录），再 `make up env=<环境>`；后端启动时自动迁移。部署前先备份数据库。CI 自动部署见 [deployment.md](deployment.md) 第 253 行一节。

## 等用户决定的可选项

- S31 发布前正式测试：每题问 3 遍，要先估价（2026-12-24 初筛每题 1 遍记账约 5 元），放低谷时段。
- test 什么时候升级。
- 《茂林源记》每问一次费用高：dev 实测一问记账 0.28 元（规则书长、没命中缓存），顾客每日上限 1 元时大约只够 3 问；要不要调上限。同一问（空地里兵力相同谁统治）两次核对不一致，没给结论，正式测试时留意。
- S29 T09：什么时候删旧的检索代码、`rule_chunk` 表和向量模型配置（清单见 [tasks](../slices/S29/tasks.md)）。
- S33 什么时候写规格；建库时联网核对规则要不要写进规格。
- 很长的规则书和每日上限冲突：超过约 11 万 token 时，每位顾客每日 1 元预留不下一次提问。目前三款都没碰到。
- 要店里提供：《茂林源记》有哪些扩展，自动森林联盟"线人""野火"两张卡的照片；《方舟动物园》"动物""卡牌"两张行动卡 II 面的照片；入库桌游的盒数和货架，《狼尔街风云》的版本。
- 上线前核实：以后新增的规则书，授权是否允许存放到服务器、每次提问把整本规则发给模型服务商（三款现有的用户 2026-12-24 已确认，[rules-assistant](../domain/rules-assistant.md) §9）。
- 集石"已拥有"桌游入库：用户 2026-12-24 说先别查，等用户要求再继续。

## 待清理（都要用户同意）

- 本机旧 worktree：`eager-kapitsa-dbe911`、`funny-zhukovsky-2fa7b6`、`gallant-cannon-1e2b1b`、`s31`（都已合并）。
- 本机临时库：`bg_s31_1`~`bg_s31_4` 已无用；`bg_s31_try`、`bg_s31_real` 等新讲解写进 `bg_t07` 后再删。
- 页面试用服务（后端 :8000、小程序 :10086、后台 :5173）由旧主会话从 `s31` worktree 启动，旧会话关闭后可能还在；占用端口时先查再停。

## 其他轨道

- IoT（305F 读写器实验）：改动未提交，进度和下一步见 `docs/iot/handoff.md`（未提交，仅本机）。`.temp/`、`experiments/`、`docs/iot/` 不要随其他提交带上。
