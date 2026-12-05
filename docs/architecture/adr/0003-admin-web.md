# 0003 店长 Web 后台：React + Vite + TypeScript + TDesign

- 状态：已采纳
- 日期：2026-12-05
- 关联：SPEC §7 / 议程 D3

## 背景
店长后台以表格、表单、报表和配置为主，另外需要一个二维门店地图。

## 候选方案
1. Ant Design：生态最大。
2. **TDesign（React）**：Web 版和小程序版风格一致，方便三端视觉统一。
3. Arco Design。

## 决定
采用 React + Vite + TypeScript + **TDesign React**。
- 服务端状态用 TanStack Query 管理；
- 少量本地 UI 状态用 Zustand；
- 门店地图先用 SVG 实现，如有需要再换 Konva；
- 图表使用 ECharts。

## 理由
- 用户选择 TDesign，看重三端视觉统一；
- 和小程序共用 React 技术栈，以及由 OpenAPI 生成的类型。

## 代价与影响
- TDesign 生态比 Ant Design 小，复杂组件可能需要自己补。
- 店员端的功能在后台里也要提供一份（店长拥有店员端的全部权限）。实现时应复用同一套 API，不复用页面代码。

## 复审条件
TDesign 缺少的关键组件导致开发成本明显上升。
