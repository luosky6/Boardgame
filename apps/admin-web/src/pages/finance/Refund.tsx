import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Dialog, Input, Select, Space, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { tt, useT } from '../../i18n'
import { useWrite } from '../common'
import { dictLabel } from '@boardgame/labels'

/**
 * 退款（TXN-08）：选一笔支付，金额默认参考金额（会员卡按剩余天数、充值按当前本金），必须填原因。
 * 团购券只能整张撤销。退款只追加记录，不改原支付。
 */
export function RefundDialog({ orderId, onClose }: { orderId: string; onClose: () => void }) {
  const { t } = useT()
  const { data } = useQuery({
    queryKey: ['refund-options', orderId],
    queryFn: () => unwrap(api.GET('/api/v1/txn/orders/{order_id}/refund-options', { params: { path: { order_id: orderId } } }))
  })
  const options = (data?.options ?? []).filter((o) => o.refundable_fen > 0)
  const [paymentId, setPaymentId] = useState<string>()
  const [amount, setAmount] = useState('')
  const [reason, setReason] = useState('')
  const opt = options.find((o) => o.payment_id === paymentId)
  useEffect(() => {
    if (!paymentId && options.length) setPaymentId(options[0].payment_id)
  }, [options, paymentId])
  useEffect(() => {
    if (opt) setAmount(fenToYuan(opt.suggested_fen))
  }, [opt])

  const submit = useWrite(
    async () => {
      const amount_fen = yuanToFen(amount)
      if (!opt || !amount_fen) throw new Error(t('金额格式不对'))
      if (!reason.trim()) throw new Error(t('请填写退款原因'))
      return unwrap(
        api.POST('/api/v1/txn/orders/{order_id}/refunds', {
          params: { path: { order_id: orderId } },
          body: { payment_id: opt.payment_id, amount_fen, reason: reason.trim(), line_ids: [] }
        })
      )
    },
    [['order', orderId], ['orders'], ['refunds']],
    // 线上退款可能要等平台处理：结果由后台任务查，失败会进异常中心
    (order) => (order.refunds.some((r) => r.payment_id === opt?.payment_id && r.status === 'PENDING') ? t('退款已提交，处理中') : t('已退款'))
  )

  return (
    <Dialog
      visible
      header={t('退款')}
      confirmBtn={{ content: t('确认退款'), theme: 'danger', loading: submit.isPending, disabled: !opt }}
      onConfirm={() => submit.mutate(undefined, { onSuccess: onClose })}
      onClose={onClose}
    >
      {!options.length ? (
        <Typography.Text>{t('没有可以退的支付。')}</Typography.Text>
      ) : (
        <Space direction='vertical' style={{ width: '100%' }}>
          <Select
            value={paymentId}
            onChange={(v) => setPaymentId(v as string)}
            options={options.map((o) => ({
              value: o.payment_id,
              label: t('{{channel}} · 已付 {{paid}} · 可退 {{refundable}}', { channel: dictLabel('txn.pay_channel', o.channel), paid: yuan(o.paid_fen), refundable: yuan(o.refundable_fen) })
            }))}
          />
          {opt && (
            <Typography.Text theme='secondary'>
              {t('参考金额 {{amount}}：', { amount: yuan(opt.suggested_fen) })}
              {tt(opt.note)}
            </Typography.Text>
          )}
          <Input suffix={t('元')} disabled={opt?.full_only} value={amount} onChange={(v) => setAmount(String(v))} />
          <Input placeholder={t('退款原因（必填）')} maxlength={64} value={reason} onChange={(v) => setReason(String(v))} />
          <Typography.Text theme='warning'>{t('退款后不能撤销。')}</Typography.Text>
        </Space>
      )}
    </Dialog>
  )
}
