# S12b 租借 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 后端

- GAM：models 加 `Rental`、库存状态 RENTED；`service/rentals.py`（租出、取消、延期、归还试算、归还、丢失、列表、我的、定时任务、押金付清回调）；`RentalSettings`（配置 `gam.rental`）；hooks 订阅 `ORDER_PAID`（来源 `RENTAL_DEPOSIT`）；jobs `gam.rental.sweep`；copies 的状态转换表排除 RENTED；placements 已只接受在架 / 在桌 / 待归位。
- TXN：`deposits.py` 泛化押金来源（预约 / 租借）；新增 `create_rental_deposit_order`、`create_rental_fee_order`（OUTSTANDING）；报表把 `RENTAL_FEE` 算经营收入（`rental_fen`），`RENTAL_DEPOSIT` 没收计入"押金没收"。
- OPS：异常类型 RENTAL_OVERDUE；订阅 `RENTAL_OVERDUE` 打开、`RENTAL_RETURNED` / `RENTAL_LOST` / `RENTAL_EXTENDED` 关闭。
- PLT：通知模板 `RENTAL_DUE_SOON`、`RENTAL_OVERDUE`（RENTAL 的 hooks 发）；实时信号沿用 board 不需要。
- IAM：权限点 `gam.rental`；数据迁移给预设店员角色。
- 测试 `tests/gam/test_rentals.py` 覆盖 S12b-AC-01~08；`make api`。

## 2. 小程序

- `services/rentals.ts`；S-15 租借管理（新页，店员分包）：列表、租出表单（扫身份码、选库存）、归还验收（配件清单、结果、赔偿、试算）、延期、取消、丢失；S-06 库存页加"租出 / 归还验收"入口；S-09 更多加入口。
- C-17 我的租借（新页，顾客分包）：C-11 加入口；押金、费用待付时跳 C-07 支付。
- 库存状态文字加"已租出"。

## 3. 后台

- M-06 加"租借"分页（设置）；M-07 收入日报加"租借"列。

## 4. 文档

- state-machines §4（RENTED）、§10（RENTAL_OVERDUE）、§11 → 新小节；erd、events、modules、permissions、IA（C-17、S-15）、core-flow §5 已实现细则、open-questions 93 起、acceptance 与追溯表、manual-tests、SPEC、CHANGELOG、handover README、CLAUDE.md。
