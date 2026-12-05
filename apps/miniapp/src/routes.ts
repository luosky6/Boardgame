/** 页面路径。页面编号对应 docs/ui/information-architecture.md */
export const ROUTES = {
  entry: '/pages/index/index',
  customer: {
    C01Home: '/customer/C01Home/index',
    C02Games: '/customer/C02Games/index',
    C10Party: '/customer/C10Party/index',
    C11Me: '/customer/C11Me/index'
  },
  staff: {
    S01Tables: '/staff/S01Tables/index',
    S05Games: '/staff/S05Games/index',
    S07Checkout: '/staff/S07Checkout/index',
    S09More: '/staff/S09More/index',
    S08Messages: '/staff/S08Messages/index'
  }
} as const

export interface TabItem {
  text: string
  url: string
}

/** 顾客端底部标签栏（IA §2）：首页 · 桌游库 · 组局 · 我的 */
export const CUSTOMER_TABS: TabItem[] = [
  { text: '首页', url: ROUTES.customer.C01Home },
  { text: '桌游库', url: ROUTES.customer.C02Games },
  { text: '组局', url: ROUTES.customer.C10Party },
  { text: '我的', url: ROUTES.customer.C11Me }
]

/** 店员端底部标签栏（IA §3）：桌况 · 桌游 · 收款核销 · 更多 */
export const STAFF_TABS: TabItem[] = [
  { text: '桌况', url: ROUTES.staff.S01Tables },
  { text: '桌游', url: ROUTES.staff.S05Games },
  { text: '收款核销', url: ROUTES.staff.S07Checkout },
  { text: '更多', url: ROUTES.staff.S09More }
]
