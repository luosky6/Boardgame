# 交接包

> 状态：生效 · 更新：2026-12-07 · 关联需求：M2、M4、M5、M6 · SPEC：§2.2、§13.1 · 切片：[S11](../slices/S11/spec.md)

MVP（S1~S11）由一人借助编码 Agent 完成，之后由接手方部署、测试，并迁移成正式微信小程序。本目录是接手的入口。

## 1. 先读什么

| 顺序 | 文档 | 用途 |
|---|---|---|
| 1 | [SPEC.md](../../SPEC.md) | 目标、范围、需求、路线、已定决策 |
| 2 | [glossary.md](../domain/glossary.md) | 术语：代码和文档里的命名以它为准 |
| 3 | [deployment.md](deployment.md) | 部署验收环境与正式环境 |
| 4 | [testing.md](testing.md) | 各类测试怎么跑；验收场景与自动化测试的追溯表 |
| 5 | [manual-tests.md](manual-tests.md) | 在验收环境逐条手工验收 |
| 6 | [miniapp-migration.md](miniapp-migration.md) | 从 H5 迁移到正式小程序：正式适配器、链接、提审 |
| 7 | [operations.md](operations.md) | 日常检查、日志、备份恢复、定时任务、故障处理 |
| — | [CONTRIBUTING.md](../../CONTRIBUTING.md) | 继续开发的流程和规则 |
| — | [CHANGELOG.md](../../CHANGELOG.md) | 每个切片交付了什么 |
| — | [main-session.md](main-session.md) | 主会话交接卡：当前进度、服务器部署到哪个提交、等决定的可选项 |
| — | [open-questions.md](../quality/open-questions.md) | 开发中先按默认值实现、等店长或接手方确认的细节 |

## 2. 现状

- **能用的**：三端全部页面、后端全部接口和业务规则、种子与演示账号、自动化测试（后端 pytest、前端单元测试、32 条浏览器冒烟）、CI、自动备份与恢复演练、HTTPS 部署配置。
- **模拟的**（正式环境前必须替换）：微信登录、微信支付、订阅消息、企业微信群机器人、扫码与 NFC（[miniapp-migration.md](miniapp-migration.md) §3）。
- **演示的**：种子里的门店、桌位、价格、会员产品、商品都是虚构的，正式价格由店长在后台发布（SPEC 议程 D5）。
- **不在 MVP 内**：UHF RFID（AC-13），见 SPEC 路线表 IoT 轨道。软件部分 I0 已完成（后台 M-14「设备」、影子模式建议、离线异常），没有硬件时用 `scripts/iot-sim.py` 模拟网关；接真实读写器要写一个网关程序，把读数按 `POST /api/v1/iot/ingest`（请求头 `X-Device-Key`，见 [I0 spec](../slices/I0/spec.md) §4 与 ADR 0009）上报，后端不用改。阈值要用两桌实测（I1）校准。租借（AC-20）已在 MVP 之后的 S12b 实现（店员端 S-15、顾客端 C-17、后台 M-06"租借"）。等位取号已取消（2026-12-07）。

## 3. 交接清单

接手方逐项确认，完成后打勾：

- [ ] 能克隆仓库，`make install`、`make verify` 在本机全部通过（[testing.md](testing.md) §1）。
- [ ] 按 [deployment.md](deployment.md) §5 部署出验收环境（HTTPS），冒烟测试和恢复演练通过。
- [ ] 按 [manual-tests.md](manual-tests.md) 完成手工验收，问题已登记。
- [ ] 读过 [open-questions.md](../quality/open-questions.md)，和店长确认了其中的业务默认值（价格、会员、优惠、阈值等）。
- [ ] 明确正式环境的服务器、域名与备案、小程序 AppID、支付商户号由谁负责（[deployment.md](deployment.md) §7）。
- [ ] 正式适配器的实现计划（[miniapp-migration.md](miniapp-migration.md) §3）。
- [ ] 备份异地保存方案（[operations.md](operations.md) §4）。
- [ ] 正式环境上线后立即用内置管理员 `admin` 登录并改密码，再绑定店长本人（[deployment.md](deployment.md) §7.3）。
- [ ] 验收环境已设置站点密码（[deployment.md](deployment.md) §3.3）。
- [ ] 能访问 CI（GitHub Actions），知道怎么看失败日志。
