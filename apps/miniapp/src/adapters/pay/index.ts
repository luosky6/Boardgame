/** 支付适配器。客户端结果只用来跳转页面，支付事实以后端回调核验为准（SPEC §8）。 */
export interface PayParams {
  orderId: string
  /** 我们的支付 ID（商户单号） */
  paymentId: string
  /** 后端下单返回的、交给平台的支付参数 */
  payload: Record<string, string>
}

export type PayResult = { status: 'submitted' } | { status: 'cancelled' } | { status: 'failed'; message: string }

export interface PayAdapter {
  pay(params: PayParams): Promise<PayResult>
}
