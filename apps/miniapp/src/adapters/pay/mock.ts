import Taro from '@tarojs/taro'
import type { PayAdapter } from './index'

export const mockPay: PayAdapter = {
  async pay(params) {
    const res = await Taro.showModal({
      title: '模拟支付',
      content: `订单 ${params.orderId}：选择支付结果`,
      confirmText: '成功',
      cancelText: '失败'
    })
    return res.confirm ? { status: 'submitted' } : { status: 'failed', message: '模拟失败' }
  }
}
