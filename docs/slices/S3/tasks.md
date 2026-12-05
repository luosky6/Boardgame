# S3 桌游资产 — 任务（tasks）

> 更新：2026-12-05 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 进行中：无（S3 已完成）
- 阻塞：无

## 任务清单

- [x] T01 GAM 迁移与模型：作品、词表、版本、版本关系、资产、库存、标签凭证、位置历史、导入批次；STR 补 `get_shelf` —— 完成标准：迁移可升可降，差异检查为空 · 关联 GAM-01~04、GAM-07
- [x] T02 目录服务：作品与扩展、编号分配、词表、版本、版本关系（成环检查）、搜索与筛选 —— 完成标准：S3-AC-08、11（后端）通过
- [x] T03 库存服务：入库、归属货架与位置历史、状态机、退役 —— 完成标准：S3-AC-06、09 通过
- [x] T04 标签凭证：NFC/QR 令牌发放与更换、UHF EPC 登记、撤销、解析 —— 完成标准：S3-AC-04、05 通过
- [x] T05 批量导入：CSV 解析、匹配、预览、整批导入、模板 —— 完成标准：S3-AC-01~03、12 通过
- [x] T06 API 路由与权限覆盖测试；`make api` —— 完成标准：S3-AC-07 通过，所有员工接口都声明了权限
- [x] T07 种子数据：词表、约 80 款作品、约 300 盒 —— 完成标准：S3-AC-10 通过
- [x] T08 小程序：C-02、C-03、S-05、S-06、扫码路由（`/g/`） —— 完成标准：lint、H5 和 weapp 构建通过
- [x] T09 后台：M-05 作品、库存、词表、导入 —— 完成标准：本地可用
- [x] T10 端到端：Nginx `/g/` 跳转、冒烟测试补充桌游库、CI 全绿 —— 完成标准：CI 通过
- [x] T11 文档：erd、events、modules、api 约定、SPEC 路线状态 —— 完成标准：文档与实现一致

## 计划外改动
- PLT `audit.record` 写入前把 before/after 转成 JSON 可序列化的值（UUID、时间等），避免各模块自己转换。
- 种子数据改用 BGG 官方 API 的真实桌游（用户 2026-12-05 决定，见 spec Q6）：新增 `seeds/bgg_fetch.py`、`make bgg-catalog`、开发依赖 defusedxml，`.env.example` 增加 `BGG_TOKEN`。
- 小程序平台适配层 `nav` 新增 `redirect`（C-03 在店员模式下替换为 S-06）。
- GAM 的 `TagIssued` / `TagIssueIn` 改名为 `AssetTagIssued` / `AssetTagIssueIn`，避免与 STR 同名模型在 OpenAPI 里冲突。
- 后台引入 TDesign 的 React 19 适配器（`tdesign-react/es/_util/react-19-adapter`）：没有它 MessagePlugin 报错，写操作的成功回调会中断（S2 页面同样受影响，一并修复）。
- 种子数据再改为优先用集石（用户 2026-12-05 表示已取得集石的抓取许可，并要求带简介和图片）：新增 `seeds/gstone_fetch.py`、`make gstone-catalog`。抓取结果含有版权内容，只存本机（`.gitignore`），图片只存集石 CDN 链接；没有本地文件时依次退回 BGG CSV、虚构数据（CI 用虚构数据）。
- 批量导入新增三个可选列：别名（`|` 分隔）、封面图链接、规则简介（只在新建作品时写入）。
- 小程序 C-02 列表和 C-03 头部显示封面图；后台作品详情显示封面、别名、规则简介。
- STR 新增公开接口 `get_shelf`（GAM 校验归属货架层时使用）。
