import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Dialog, Input, MessagePlugin, Select, Space, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { tt, useT } from '../../i18n'
import { useSafeWrite } from '../../pending'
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
  const [via, setVia] = useState<Schemas['RefundIn']['offline_channel']>()
  const opt = options.find((o) => o.payment_id === paymentId)
  useEffect(() => {
    if (!paymentId && options.length) setPaymentId(options[0].payment_id)
  }, [options, paymentId])
  useEffect(() => {
    if (opt) setAmount(fenToYuan(opt.suggested_fen))
    setVia(undefined)
  }, [opt])

  const refund = useSafeWrite<Schemas['RefundIn'], Schemas['OrderOut']>({
    op: `refund:${orderId}`,
    send: (body, key) =>
      unwrap(api.POST('/api/v1/txn/orders/{order_id}/refunds', { params: { path: { order_id: orderId } }, body, headers: { 'Idempotency-Key': key } })),
    text: (b) => `${t('退款')} ${b.offline_channel ? `${dictLabel('txn.pay_channel', b.offline_channel)} ` : ''}${yuan(b.amount_fen)}`,
    current: async () => {
      const o = await unwrap(api.GET('/api/v1/txn/orders/{order_id}', { params: { path: { order_id: orderId } } }))
      // 平台还没出结果的退款不算在“已退”里，要另外写明
      const waiting = o.refunds.filter((r) => r.status === 'PENDING').map((r) => yuan(r.amount_fen))
      const now = t('后台现在的记录：已付 {{paid}}，已退 {{refunded}}。', { paid: yuan(o.paid_fen), refunded: yuan(o.refunded_fen) })
      return waiting.length ? `${now} ${t('另有退款正在处理：{{list}}。', { list: waiting.join(t('、')) })}` : now
    },
    invalidate: [['order', orderId], ['orders'], ['refunds'], ['refund-options', orderId]],
    // 线上退款可能要等平台处理：结果由后台任务查，失败会进异常中心
    done: (order, b) => (order.refunds.some((r) => r.payment_id === b.payment_id && r.status === 'PENDING') ? t('退款已提交，处理中') : t('已退款'))
  })
  const submit = () => {
    const amount_fen = yuanToFen(amount)
    if (!opt || !amount_fen) return void MessagePlugin.error(t('金额格式不对'))
    if (opt.offline_only && !via) return void MessagePlugin.error(t('请选择退款方式'))
    if (!reason.trim()) return void MessagePlugin.error(t('请填写退款原因'))
    void refund.submit({ payment_id: opt.payment_id, amount_fen, reason: reason.trim(), line_ids: [], expected_excess_fen: data?.excess_fen, ...(opt.offline_only && { offline_channel: via }) }, onClose)
  }

  return (
    <Dialog
      visible
      header={t('退款')}
      confirmBtn={{ content: t('确认退款'), theme: 'danger', loading: refund.busy, disabled: !opt || !!refund.notice }}
      onConfirm={submit}
      onClose={onClose}
    >
      {refund.notice ?? (!options.length ? (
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
          {!!data?.excess_fen && <Typography.Text>{t('这张订单还有多收的 {{amount}} 没退。', { amount: yuan(data.excess_fen) })}</Typography.Text>}
          {opt?.offline_only && (
            <>
              <Typography.Text theme='warning'>{t('付款人已注销账号，不能退回储值。请线下把钱退给付款人，再在这里登记；赠送金额不退。')}</Typography.Text>
              <Select
                placeholder={t('请选择退款方式')}
                value={via ?? undefined}
                onChange={(v) => setVia(v as 'CASH' | 'OTHER_OFFLINE')}
                options={(['CASH', 'OTHER_OFFLINE'] as const).map((c) => ({ value: c, label: dictLabel('txn.pay_channel', c) }))}
              />
            </>
          )}
          <Input suffix={t('元')} disabled={opt?.full_only} value={amount} onChange={(v) => setAmount(String(v))} />
          <Input placeholder={t('退款原因（必填）')} maxlength={64} value={reason} onChange={(v) => setReason(String(v))} />
          <Typography.Text theme='warning'>{t('退款后不能撤销。')}</Typography.Text>
        </Space>
      ))}
    </Dialog>
  )
}
