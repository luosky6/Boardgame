# S28c 数据字典 — 任务（tasks）

> 更新：2026-12-22 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 进度：✅ 已完成（2026-12-22），未部署。
- 已定决定：键值归程序，显示归字典；桌位状态颜色锁定；只有三个类型可扩展。
- 踩过的坑：测试清表要保留两张字典表；会改字典的测试用 `tests/plt/dict_helpers.py` 的 `restore_dicts` 夹具还原。组件里取 `dictLabel` 也要调用 `useT()`，否则字典变化时不会重渲染。
- 未提交改动：无。
- 阻塞：无。

## 任务清单

- [x] T01 默认值文件和迁移 0060 —— 完成标准：升级、降级、再升级通过；表与默认值一致；AC-01
- [x] T02 `service/dicts.py`、接口、审计、错误码 —— AC-06、09、10、11、15
- [x] T03 团购平台、采购渠道、维护类型改为校验字典 —— AC-04、05
- [x] T04 后端通知、助手、登记、外部数据改读字典 —— AC-02
- [x] T05 `packages/labels` 生成默认值与取值函数；`make api` —— AC-07、08
- [x] T06 后台替换、字典维护页、审计模块筛选 —— AC-03、13、14
- [x] T07 小程序替换、补标签样式 —— AC-02、03、13
- [x] T08 源码扫描 —— AC-12
- [x] T09 浏览器核对；`make lint`、`make test`、`make weapp`
- [x] T10 erd、modules、i18n、CHANGELOG、SPEC 路线

## 计划外改动

- 采购渠道的 CHECK 实际在 `gam.game_copy`（`ck_game_copy_purchase_channel`），不是方案写的 `gam.asset`。
- 桌况图例和空桌上的"预定"改为字典里的"已预留"，和首页一致。
- 设计令牌加 `violet`、`violet-light`；两端 `tsconfig` 打开 `allowImportingTsExtensions`（`packages/labels` 引用生成的 `defaults.gen.ts`，node 直接跑测试需要写扩展名）。
- "恢复默认"放在编辑弹窗里，不占表格宽度；数据字典分页不显示"规则按版本发布"的说明，因为字典保存即生效。
- `lint-i18n` 的第 5 项由检查 `packages/labels` 显示名改为检查字典类型名称的译文。
