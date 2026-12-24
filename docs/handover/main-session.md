# 主会话交接卡

> 状态：滚动更新 · 更新：2026-12-24 · 关联：全部切片的开发流程 · SPEC §14 · 用法见 [agent-collaboration.md §8.4](../architecture/agent-collaboration.md)

主会话换新时从这里接手：旧会话输入 `/handoff` 更新本卡，新会话输入 `/takeover` 读本卡。只放不属于任何切片的事项；切片内的进度看各切片 `tasks.md` 的状态卡。处理完的条目直接删掉。

## 当前进度

- **S29 规则助手重构**（整本规则直接回答，迁移 0069~0071，没有新的环境变量和依赖）T01~T08 已完成并推送，未部署；状态见 [tasks](../slices/S29/tasks.md)。剩 T09 删除旧代码，要等规则库都换成新格式、用户同意。
- 三款规则库只在本机：数据库备份 `backend/seeds/data/gstone/rules/_eval-s29/t07/bg_t07.dump`（不进仓库），本机 `boardgame-db-1` 里的临时库 `bg_t07` 也先别删。《并购》店里是 Renegade 2023 版，已用英文规则书手工重写草稿（用户要求重建不用 API），4 条没写清楚的已由用户定好，还没有用真实模型测试（用户要求放在低谷时段测）；原来的中文版草稿作废；《茂林源记》已手工补齐讲稿、常问问题和测试题，3 条没写清楚的已由用户定好，还没有测试（和《并购》一起放在低谷测），用的是官网资料，只能在本机用。《方舟动物园》已改用英文 1.2 版手工重建，还没有测试，用户同意和另外两款一起在低谷测。
- **S30 门店助手修复**：已完成（迁移 0072，没有新的环境变量和依赖），未部署，状态见 [tasks](../slices/S30/tasks.md)。**S32 事件、退款与支付顺序、文件备份修复**：没有迁移和新环境变量，未部署，状态见 [tasks](../slices/S32/tasks.md)；部署时 `backup` 容器要重建（多挂了 `agt-files` 卷）。**S31 规则讲解重新设计与规则库分层**：规格已冻结（用户 2026-12-24 确认），S30 已完成，等用户说开始（[spec](../slices/S31/spec.md)、[plan](../slices/S31/plan.md)、[ADR 0018](../architecture/adr/0018-rule-kb-layers-and-teaching.md)）。
- S29 之前完成的是 S24c 补充：核对没读到的图表（提交号见 `git log`；迁移 0068），之前是 S24b 完整教学（迁移 0067），之前是 S24c 规则书建库（迁移 0066，后端新增依赖 pypdfium2、pillow），之前是 S27f 找规则（迁移 0065，新环境变量 `AGENT_WEB_PROVIDER`、`RULES_DOWNLOAD_ALLOW_NETS`）、S27e 采购录入（没有迁移，后端新增依赖 openpyxl、defusedxml）。main 已含 S27a~S27d 门店助手（agent 引擎、待确认卡片、经营分析、店长工作台 `/admin/agent`，迁移 0055~0058），此前有 S24a（规则问答，线上用模拟模型且没有规则资料）、S25、S26。
- S28a（支付超时关闭、死锁修复，没有迁移）、S28b（权限点资料和后台菜单存数据库，迁移 0059）、S28c（数据字典，迁移 0060）、S28d（业务参数、单价合并、集石对照，迁移 0061、0062）、S28e（审核遗留问题：点单上限、设置并发、退款收尾、模型变量、Nginx，迁移 0063、0064）已完成，未部署。用户 2026-12-22 决定先不部署。下一个切片是 S31。
- 其他候选：采购录入识别图片和 PDF（用户 2026-12-22 暂不做；DeepSeek 已有 OCR 接口，每千页 1.5 元，可用同一个密钥）；S24a 的回答方式已由 S29 取代。
- 没有正在运行的子会话。IoT 子会话 [Continue 305F RFID reader experiments](#local_cab993f0-e54c-4bd0-8098-4192d2c9e4cf) 自 12-18 起空闲，未归档。

## 服务器（118.25.23.33，登录用户 `ubuntu`）

| 环境 | 目录 | 端口 | 部署到 |
|---|---|---|---|
| dev | `~/boardgame` | 8090 | `2b9ed6a`（2026-12-22），迁移到 0054；S27a~S28e、S27f、S24c、S24b、S29、S30、S32 未部署（迁移 0055~0072、环境变量 `PAY_TIMEOUT_MINUTES` 停用、新卷 `agt-files`、Nginx 新配置） |
| test | `~/boardgame-test` | 8091 | `2bd5119`（2026-12-17），迁移到 0052 |
| prod | `~/boardgame-prod` | — | 未运行 |

- dev 部署前备份：`backups/boardgame-20261222T010655Z.dump`。回滚到上一版用代码 `~/boardgame.rollback-1012c19` 和镜像标签 `1012c19`（`boardgame-backend`、`boardgame-web`），这次没有迁移；更早的 `~/boardgame.rollback-2bd5119` 和标签 `2bd5119` 仍在。迁移不自动降级，跨迁移回滚要连备份一起恢复。
- **test 的每日备份写错了目录**：12-17 换目录后备份容器没有重建，一直写进 `~/boardgame-test.old-202612171012/backups/test/`。修正前**不能删这个旧目录**；修法是在 `~/boardgame-test` 执行 `make compose env=test args="up -d --force-recreate --no-deps backup"`，再把旧目录里 12-17 之后的备份拷过来。dev 已这样修好（2026-12-21），`~/boardgame.old-202612171016` 确认后可删（需用户同意）。
- 磁盘：2026-12-22 清掉全部构建缓存（23 GB，`docker builder prune -a`，用户同意）后为 44%，剩 27 GB；下次构建要重新下载依赖，会慢一些。旧镜像标签 `2bd5119`、`1012c19` 留作回滚，约 1.9 GB。
- 手工部署方法：本机没有 rsync，用 `git archive` 打包、scp 上传，在部署目录里原地替换代码，保留 `.env*`、`backups/`、`certs/`（不要整个换目录，否则备份容器仍写旧目录），再 `make up env=<环境>`；后端启动时自动迁移。部署前先备份数据库。CI 自动部署见 [deployment.md](deployment.md) 第 253 行一节。

## 等用户决定的可选项

- 本机旧 worktree `eager-kapitsa-dbe911`、`funny-zhukovsky-2fa7b6` 可不可以删（需用户同意；有没有改动看会话开始时的状态报告）。
- S27a~S28e、S27f、S24c、S24b、S29 什么时候部署到 dev（用户 2026-12-22：先不部署）。部署时如果店里保存过门店助手的费用设置，要在后台把每位顾客每日上限改成 1 元。
- S29 T09：什么时候删旧的检索代码、`rule_chunk` 表和向量模型配置（清单见 [tasks](../slices/S29/tasks.md)）。
- 很长的规则书和每日上限冲突：超过约 11 万 token 时，每位顾客每日 1 元预留不下一次提问。目前三款都没碰到。
- 店里《茂林源记》有哪些扩展，发布前要确认。
- 《方舟动物园》行动卡 II 面的数字表官方文件里没有，要店里拍"动物""卡牌"两张行动卡的 II 面。
- 上线前核实：规则书授权是否允许每次提问都把整本规则发给模型服务商（[rules-assistant](../domain/rules-assistant.md) §9）。

## 其他轨道

- IoT（305F 读写器实验）：改动未提交，进度和下一步见 `docs/iot/handoff.md`（未提交，仅本机）。`.temp/`、`experiments/`、`docs/iot/` 不要随其他提交带上。
