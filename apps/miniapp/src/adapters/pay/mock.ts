import { t } from '@boardgame/i18n'
import Taro from '@tarojs/taro'
import { call } from '@/services/api'
import type { PayAdapter } from './index'

export const mockPay: PayAdapter = {
  async pay(params) {
    const res = await Taro.showModal({
      title: t('模拟支付'),
      content: t('订单 {{id}}：选择支付结果', { id: params.orderId }),
      confirmText: t('成功'),
      cancelText: t('失败')
    })
    if (!res.confirm) return { status: 'failed', message: t('模拟失败') }
    // 开发环境：由后端构造签名回调走正式回调入口（S5a spec §4.4），生产环境没有这个接口
    await call(`/api/v1/_dev/txn/mock-pay/${params.paymentId}`, { method: 'POST', idempotent: false })
    return { status: 'submitted' }
  }
}
