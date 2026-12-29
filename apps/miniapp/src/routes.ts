import { N_ } from '@boardgame/i18n'
import type { IconName } from './components/Icon/paths'

/** 页面路径。页面编号对应 docs/ui/information-architecture.md */
export const ROUTES = {
  entry: '/pages/index/index',
  customer: {
    C01Home: '/customer/C01Home/index',
    C02Games: '/customer/C02Games/index',
    C03Game: '/customer/C03Game/index',
    /** 想玩清单（S10b） */
    C04Wishlist: '/customer/C04Wishlist/index',
    C10Party: '/customer/C10Party/index',
    /** 拼团详情（C-10 子页，S7b）：大厅、我的拼团、分享链接打开 */
    PartyDetail: '/customer/PartyDetail/index',
    /** 新建预约（S14c，从 C-10、C-01 桌位卡进入） */
    ReserveNew: '/customer/ReserveNew/index',
    /** 发起拼团（S14c，C-10 右下按钮） */
    PartyNew: '/customer/PartyNew/index',
    C11Me: '/customer/C11Me/index',
    C12Member: '/customer/C12Member/index',
    C13Bills: '/customer/C13Bills/index',
    /** 个人数据与报告（S9b）：`?period=` 为某一期报告 */
    C14Data: '/customer/C14Data/index',
    /** 我的优惠券（S10a） */
    C16Coupons: '/customer/C16Coupons/index',
    /** 我的租借（S12b） */
    C17Rentals: '/customer/C17Rentals/index',
    /** 我的对局（S13c，仅作参考） */
    C18Matches: '/customer/C18Matches/index',
    /** 全部桌游（S16，原 C-02 完整列表；C-02 首页进入） */
    C19AllGames: '/customer/C19AllGames/index',
    /** 即将到店（S16，C-02 首页进入） */
    C20Upcoming: '/customer/C20Upcoming/index',
    C21Points: '/customer/C21Points/index',
    C22Badges: '/customer/C22Badges/index',
    /** 桌游助手（S24a；C-06、C-03 进入） */
    C23Rules: '/customer/C23Rules/index',
    /** 结算分数（S35；C-06、C-23 进入） */
    C24Score: '/customer/C24Score/index',
    C05Table: '/customer/C05Table/index',
    C06Play: '/customer/C06Play/index',
    C07Pay: '/customer/C07Pay/index',
    C08PayResult: '/customer/C08PayResult/index',
    C09Order: '/customer/C09Order/index',
    C15Login: '/customer/C15Login/index',
    /** 员工邀请确认（IA 未编号，S2 新增）：任何登录用户扫邀请码后打开 */
    InviteConfirm: '/customer/InviteConfirm/index'
  },
  staff: {
    S01Tables: '/staff/S01Tables/index',
    S02Register: '/staff/S02Register/index',
    S03Session: '/staff/S03Session/index',
    S05Games: '/staff/S05Games/index',
    S06Copy: '/staff/S06Copy/index',
    S07Checkout: '/staff/S07Checkout/index',
    S09More: '/staff/S09More/index',
    S08Messages: '/staff/S08Messages/index',
    /** 店员代点单（IA 未编号，S5c 新增；从玩家操作进入） */
    S10Order: '/staff/S10Order/index',
    /** S-10 预约与拼团管理（S7a 预约；S7b 加拼团） */
    S10Reservations: '/staff/S10Reservations/index',
    /** S8b：S-11 每日检查、S-12 交接班、S-13 快速登记、S-14 我的工作记录（IA S-09 入口） */
    S11Checklist: '/staff/S11Checklist/index',
    S12Handover: '/staff/S12Handover/index',
    S13Register: '/staff/S13Register/index',
    S14Work: '/staff/S14Work/index',
    /** S-15 租借管理（S12b；S-09 更多、S-06 库存页进入） */
    S15Rentals: '/staff/S15Rentals/index',
    /** S-16 配件检查（S13c；S-09 更多、S-06 库存页进入） */
    S16Inspections: '/staff/S16Inspections/index',
    S17Redeem: '/staff/S17Redeem/index',
    /** S-18 规则速查（S24a；S-09 更多、S-03 会话详情进入） */
    S18Rules: '/staff/S18Rules/index',
    /** S-19 结算分数（S35；S-18 进入） */
    S19Score: '/staff/S19Score/index',
    /** 后台扫码登录确认（IA 未编号，S2 新增） */
    AdminLoginConfirm: '/staff/AdminLoginConfirm/index',
    /** 扫顾客身份码后的识别结果（IA 未编号，S2 新增；S-02 锁桌向导复用） */
    IdentityResult: '/staff/IdentityResult/index'
  },
  /** 店长模式（S20，只给店长）：M-01 今日总览 · M-02 桌游 · M-03 会员 · M-04 全部功能 */
  manager: {
    M01Overview: '/manager/M01Overview/index',
    M02Games: '/manager/M02Games/index',
    M03Members: '/manager/M03Members/index',
    M04More: '/manager/M04More/index'
  }
} as const

export interface TabItem {
  text: string
  url: string
  /** 图标名（components/Icon，S14a） */
  icon: IconName
}

/** 顾客端底部标签栏（IA §2）：首页 · 桌游库 · [会员码] · 组局 · 我的；中间的会员码不是页面，由 TabBar 弹层（S14a） */
export const CUSTOMER_TABS: TabItem[] = [
  { text: N_('首页'), icon: 'home', url: ROUTES.customer.C01Home },
  { text: N_('桌游库'), icon: 'box', url: ROUTES.customer.C02Games },
  { text: N_('组局'), icon: 'people', url: ROUTES.customer.C10Party },
  { text: N_('我的'), icon: 'user', url: ROUTES.customer.C11Me }
]

/** 店员端底部标签栏（IA §3）：桌况 · 桌游 · 收款核销 · 更多 */
export const STAFF_TABS: TabItem[] = [
  { text: N_('桌况'), icon: 'map', url: ROUTES.staff.S01Tables },
  { text: N_('桌游'), icon: 'box', url: ROUTES.staff.S05Games },
  { text: N_('收款核销'), icon: 'coin', url: ROUTES.staff.S07Checkout },
  { text: N_('更多'), icon: 'more', url: ROUTES.staff.S09More }
]

/** 店长模式底部标签栏（S20）：总览 · 桌游 · [扫码] · 会员 · 更多 */
export const MANAGER_TABS: TabItem[] = [
  { text: N_('总览'), icon: 'chart', url: ROUTES.manager.M01Overview },
  { text: N_('桌游'), icon: 'box', url: ROUTES.manager.M02Games },
  { text: N_('会员'), icon: 'people', url: ROUTES.manager.M03Members },
  { text: N_('更多'), icon: 'more', url: ROUTES.manager.M04More }
]
