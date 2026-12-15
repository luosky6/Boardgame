import { t } from '@boardgame/i18n'
import Taro from '@tarojs/taro'
import type { AuthAdapter } from './index'

/** 演示身份，与后端种子数据一致（backend/seeds DEMO_ACCOUNTS）。code 格式为后端模拟登录的约定。 */
export const DEMO_USERS = [
  { name: 'demo-customer', label: '演示顾客' }, // i18n-exempt 演示数据
  { name: 'demo-staff', label: '演示店员' }, // i18n-exempt 演示数据
  { name: 'demo-manager', label: '演示店长' } // i18n-exempt 演示数据
] as const

export const mockAuth: AuthAdapter = {
  async login() {
    const res = await Taro.showActionSheet({ itemList: DEMO_USERS.map((u) => `${u.label}（${u.name}）`) })
    return { code: `mock:${DEMO_USERS[res.tapIndex].name}` }
  },
  async getPhoneCode() {
    const res = await Taro.showModal({
      title: t('模拟授权手机号'),
      content: t('使用演示号码 138****0000？'),
      cancelText: t('取消', { ctx: 'btn' }),
      confirmText: t('确定', { ctx: 'btn' })
    })
    return res.confirm ? 'mock-phone:13800000000' : null
  }
}
