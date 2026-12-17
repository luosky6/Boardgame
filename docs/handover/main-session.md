# 主会话交接卡

> 状态：滚动更新 · 更新：2026-12-17 · 关联：全部切片的开发流程 · SPEC §14 · 用法见 [agent-collaboration.md §8.4](../architecture/agent-collaboration.md)

主会话换新时从这里接手：旧会话输入 `/handoff` 更新本卡，新会话输入 `/takeover` 读本卡。只放不属于任何切片的事项；切片内的进度看各切片 `tasks.md` 的状态卡。处理完的条目直接删掉。

## 当前进度

- 已推送到 `782440f`（main）。S22 多语言、S23 写死数字改为可配置都已完成，没有进行中的切片。
- 没有正在运行的子会话。

## 服务器（118.25.23.33）

| 环境 | 目录 | 端口 | 部署到 |
|---|---|---|---|
| dev | `~/boardgame` | 8090 | `f150fb6`（S23），迁移到 0051 |
| test | `~/boardgame-test` | 8091 | `f150fb6`（S23），迁移到 0051 |
| prod | `~/boardgame-prod` | — | 未运行 |

- 之后的 `782440f` 及本卡所在提交只改文档，不需要重新部署。
- 手工部署方法：本机没有 rsync，用 `git archive` 打包、scp 上传，在服务器上解到新目录，拷入旧目录的 `.env*`、`backups/`、`certs/` 后换目录，再 `make up env=<环境>`；后端启动时自动迁移。部署前先备份数据库。CI 自动部署见 [deployment.md](deployment.md) 第 253 行一节。
- 待清理：`~/boardgame.old-202612151758`、`~/boardgame-test.old-202612151758`（磁盘 77%）。删除前需用户同意。

## 等用户决定的可选项

1. 购物车合并时超过单项上限，会被自动截到上限，不提示顾客。

## 其他轨道

- IoT（305F 读写器实验）：改动未提交，进度和下一步见 [docs/iot/handoff.md](../iot/handoff.md)。`.temp/`、`experiments/`、`docs/iot/` 不要随其他提交带上。
