import Taro from '@tarojs/taro'
import type { AuthAdapter } from './index'

/** 演示用户。code 的格式和后端的模拟登录约定一致（S2 实现）。 */
export const DEMO_USERS = ['demo-customer', 'demo-staff', 'demo-manager'] as const

export const mockAuth: AuthAdapter = {
  async login() {
    const res = await Taro.showActionSheet({ itemList: [...DEMO_USERS] })
    return { code: `mock:${DEMO_USERS[res.tapIndex]}` }
  }
}
