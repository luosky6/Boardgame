import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { confirm, scan, toast } from '@/adapters'
import Icon from '@/components/Icon'
import QrCode from '@/components/QrCode'
import { N_, useT } from '@/i18n'
import { errorText } from '@/services/api'
import { fenToYuan, remainText, yuan, yuanToFen } from '@/services/money'
import { CHANNEL_TEXT, shop, voucherText, type RefundOptions, type VoucherType } from '@/services/shop'
import { ORDER_STATUS, txn, type AdjustKind, type Order } from '@/services/txn'

interface Props {
  order: Order
  can: (perm: string) => boolean
  /** 服务端时间 − 本机时间 */
  offset: number
  /** 收款、改价成功后（返回最新订单） */
  onChanged: (order: Order) => void
}

const CHANNELS = [
  { value: 'CASH', text: N_('现金') },
  { value: 'OTHER_OFFLINE', text: N_('店内收款码 / 其他') }
] as const

const ADJUSTS: Array<{ kind: AdjustKind; text: string; perm: string }> = [
  { kind: 'DISCOUNT', text: N_('打折'), perm: 'txn.discount' },
  { kind: 'ROUND_OFF', text: N_('抹零'), perm: 'txn.discount' },
  { kind: 'WAIVE', text: N_('免单'), perm: 'txn.waive' }
]

/**
 * 订单明细与收款（S-07 结账单、欠款补缴共用）：每个玩家一行、改价行、已付 / 应付；
 * 登记线下收款、出示订单码（顾客扫码到 C-07 支付）、扫会员码扣储值（S5b）、打折抹零免单；
 * 核销团购券、退款（S5c）。金额全部由后端计算。
 */
/** 明细文案里的"N 分钟"只改显示：满 1 小时写成"x 小时 y 分"（整小时只写"x 小时"） */
function durationText(text: string, t: typeof import('@boardgame/i18n').t): string {
  return text.replace(/(\d+) 分钟/g, (_m, n: string) => { // i18n-exempt 解析后端明细文案里的中文
    const total = Number(n)
    const h = Math.floor(total / 60)
    const m = total % 60
    if (h === 0) return t('{{m}} 分', { m })
    return m === 0 ? t('{{h}} 小时', { h }) : t('{{h}} 小时 {{m}} 分', { h, m })
  })
}

export default function OrderPanel({ order, can, offset, onChanged }: Props) {
  const { t } = useT()
  const [now, setNow] = useState(() => Date.now() + offset)
  const [mode, setMode] = useState<'pay' | 'qr' | 'adjust' | 'voucher' | 'refund'>()
  const [vtypes, setVtypes] = useState<VoucherType[]>([])
  const [vtype, setVtype] = useState(0)
  const [vseat, setVseat] = useState(0)
  const [refundOpts, setRefundOpts] = useState<RefundOptions>()
  const [refundIdx, setRefundIdx] = useState(0)
  const [channel, setChannel] = useState(0)
  const [amount, setAmount] = useState('')
  const [adjust, setAdjust] = useState(0)
  const [value, setValue] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() + offset), 1000)
    return () => clearInterval(timer)
  }, [offset])

  const payable = order.status === 'QUOTED' || order.status === 'OUTSTANDING'
  const remain = remainText(order.quote_expires_at, now)
  const expired = order.status === 'QUOTED' && order.paid_fen === 0 && !!order.quote_expires_at && !remain
  const adjustOptions = ADJUSTS.filter((a) => can(a.perm))
  const seatLines = order.lines.filter((l) => l.kind === 'SEAT_TIME' && l.ref_id)
  const voucherOk = ['CHECKOUT', 'SEAT_DEBT', 'PRODUCT'].includes(order.source_type) && can('txn.voucher.redeem')
  const refundable = (order.status === 'PAID' || order.overpaid) && order.refunded_fen < order.paid_fen && can('txn.refund')

  const run = async (fn: () => Promise<Order>, done: string) => {
    setBusy(true)
    try {
      const out = await fn()
      toast(done)
      setMode(undefined)
      setValue('')
      setReason('')
      onChanged(out)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const pay = () => {
    const fen = yuanToFen(amount || fenToYuan(order.due_fen))
    if (fen === null || fen <= 0) return toast(t('请输入正确的金额'))
    if (fen > order.due_fen) return toast(t('不能超过未付金额 {{amount}}', { amount: yuan(order.due_fen) }))
    return run(() => txn.offline(order.id, CHANNELS[channel].value, fen), t('已登记收款'))
  }

  /** 扫顾客动态会员码扣储值：扫码只识别身份，确认后才扣款（硬性规则 7） */
  const walletPay = async () => {
    const result = await scan.scan()
    if (!result) return
    const price = order.wallet_price_fen < order.due_fen ? t('（储值价 {{amount}}）', { amount: yuan(order.wallet_price_fen) }) : ''
    if (!(await confirm(t('扣储值'), t('从顾客储值扣款支付 {{amount}}{{price}}？余额不足时扣完余额，剩余再收。', { amount: yuan(order.due_fen), price }))))
      return
    await run(() => txn.walletPay(order.id, result.value), t('已扣储值'))
  }

  const openVoucher = async () => {
    try {
      const list = await shop.voucherTypes()
      if (!list.length) return toast(t('后台还没有登记团购券类型'))
      setVtypes(list)
      setVtype(0)
      setVseat(0)
      setValue('')
      setMode('voucher')
    } catch (e) {
      toast(errorText(e))
    }
  }

  const redeem = () => {
    const vt = vtypes[vtype]
    if (!vt) return
    if (!value.trim()) return toast(t('请输入券码'))
    const seat = vt.kind === 'HOURS' ? seatLines[vseat]?.ref_id : null
    if (vt.kind === 'HOURS' && !seat) return toast(t('这张订单里没有可抵扣时长的玩家'))
    return run(() => shop.redeemVoucher(order.id, { voucher_type_id: vt.id, code: value.trim(), seat_id: seat }), t('已核销'))
  }

  const openRefund = async () => {
    try {
      const opts = await shop.refundOptions(order.id)
      if (!opts.options.length) return toast(t('没有可退的支付'))
      setRefundOpts(opts)
      setRefundIdx(0)
      setAmount(fenToYuan(opts.options[0].suggested_fen))
      setReason('')
      setMode('refund')
    } catch (e) {
      toast(errorText(e))
    }
  }

  const doRefund = async () => {
    const opt = refundOpts?.options[refundIdx]
    if (!opt) return
    const fen = opt.full_only ? opt.refundable_fen : yuanToFen(amount)
    if (fen === null || fen <= 0) return toast(t('请输入正确的金额'))
    if (fen > opt.refundable_fen) return toast(t('不能超过 {{amount}}', { amount: yuan(opt.refundable_fen) }))
    if (!reason.trim()) return toast(t('请填写原因'))
    if (!(await confirm(t('退款'), t('退回{{channel}} {{amount}}？退款后不能撤销。', { channel: t(CHANNEL_TEXT[opt.channel] ?? opt.channel), amount: yuan(fen) })))) return
    await run(() => shop.refund(order.id, { payment_id: opt.payment_id, amount_fen: fen, reason: reason.trim() }), t('已退款'))
  }

  const doAdjust = () => {
    const a = adjustOptions[adjust]
    if (!a) return
    if (!reason.trim()) return toast(t('请填写原因'))
    if (a.kind === 'DISCOUNT') {
      const pct = Number(value)
      if (!Number.isInteger(pct) || pct < 1 || pct > 99) return toast(t('折扣填 1~99（例如 9 折填 90）'))
      return run(() => txn.adjust(order.id, { kind: 'DISCOUNT', rate_pct: pct, reason: reason.trim() }), t('已打折'))
    }
    if (a.kind === 'ROUND_OFF') {
      const fen = yuanToFen(value)
      if (fen === null || fen <= 0) return toast(t('请输入抹零金额'))
      return run(() => txn.adjust(order.id, { kind: 'ROUND_OFF', amount_fen: fen, reason: reason.trim() }), t('已抹零'))
    }
    return run(() => txn.adjust(order.id, { kind: 'WAIVE', reason: reason.trim() }), t('已免单'))
  }

  return (
    <View>
      <View className='list'>
        <View className='list__head'>
          <Text>{t('订单')} {order.code}</Text>
          <Text className={`tag ${order.status === 'PAID' ? 'tag--success' : 'tag--warning'}`}>{t(ORDER_STATUS[order.status] ?? order.status)}</Text>
        </View>
        {order.lines.map((l) => (
          <View key={l.id} className='kv'>
            <Text className='kv__k'>{durationText(l.description, t)}</Text>
            <Text className={`kv__v ${l.amount_fen < 0 ? 'price-off' : ''}`}>{l.amount_fen < 0 ? `−${yuan(-l.amount_fen)}` : yuan(l.amount_fen)}</Text>
          </View>
        ))}
        {order.payments.map((p) => (
          <View key={p.id} className='kv'>
            <Text className='kv__k'>{t('已付')} · {t(CHANNEL_TEXT[p.channel] ?? p.channel)}</Text>
            <Text className='kv__v muted'>{yuan(p.amount_fen)}</Text>
          </View>
        ))}
        {order.vouchers.map((v) => (
          <View key={v.id} className='kv'>
            <Text className='kv__k'>
              {t('团购券')} {v.platform} {v.code}
              {v.status === 'REVERSED' ? t('（已撤销）') : ''}
            </Text>
            <Text className='kv__v muted'>{yuan(v.amount_fen)}</Text>
          </View>
        ))}
        {order.refunds.map((r) => (
          <View key={r.id} className='kv'>
            <Text className='kv__k error'>
              {t('退款')} · {t(CHANNEL_TEXT[r.channel] ?? r.channel)}
              {r.status === 'SUCCEEDED' ? '' : t('（处理中）')}
            </Text>
            <Text className='kv__v error'>-{yuan(r.amount_fen)}</Text>
          </View>
        ))}
        {payable && order.wallet_price_fen < order.due_fen && (
          <View className='kv'>
            <Text className='kv__k'>{t('储值支付价')}</Text>
            <Text className='kv__v muted'>{yuan(order.wallet_price_fen)}</Text>
          </View>
        )}
        <View className='order-total'>
          <Text className='list__title'>{payable ? t('应收') : t('合计')}</Text>
          <Text className='order-total__v'>{yuan(payable ? order.due_fen : order.total_fen)}</Text>
        </View>
        {payable && order.due_fen !== order.total_fen && (
          <View className='kv'>
            <Text className='kv__k'>{t('合计')}</Text>
            <Text className='kv__v'>{yuan(order.total_fen)}</Text>
          </View>
        )}
        {(order.status === 'QUOTED' && order.paid_fen === 0) || order.payment_in_progress || order.overpaid ? (
          <View style={{ paddingBottom: '12px' }}>
            {order.status === 'QUOTED' && order.paid_fen === 0 && (
              <Text className={expired ? 'error' : 'muted'}>{expired ? t('报价已过期，请重新报价') : t('报价保留 {{remain}}', { remain })}</Text>
            )}
            {order.payment_in_progress && <Text className='muted'> · {t('顾客正在线上支付…')}</Text>}
            {order.overpaid && <Text className='error'>{t('订单作废后收到付款（多收），请到后台处理')}</Text>}
          </View>
        ) : null}
      </View>

      {payable && !expired && !mode && (
        <View>
          <View className='option' onClick={() => setMode('qr')}>
            <Icon name='qr' size={36} />
            <View className='list__main'>
              <Text className='list__title'>{t('出示订单码')}</Text>
              <Text className='muted'>{t('顾客用微信扫码支付')}</Text>
            </View>
            <View className='option__radio' />
          </View>
          {can('txn.payment.offline') && order.source_type !== 'TOPUP' && order.wallet_cap_fen > 0 && (
            <View className='option' onClick={busy ? undefined : walletPay}>
              <Icon name='user' size={36} />
              <View className='list__main'>
                <Text className='list__title'>{t('扫会员码扣储值')}</Text>
                <Text className='muted'>{t('按储值支付价扣款')}</Text>
              </View>
              <View className='option__radio' />
            </View>
          )}
          {can('txn.payment.offline') && (
            <View className='option' onClick={() => (setMode('pay'), setAmount(fenToYuan(order.due_fen)))}>
              <Icon name='coin' size={36} />
              <View className='list__main'>
                <Text className='list__title'>{t('登记线下收款')}</Text>
                <Text className='muted'>{t('现金 / 店内收款码，收到后登记，记录收款人')}</Text>
              </View>
              <View className='option__radio' />
            </View>
          )}
          {(voucherOk || adjustOptions.length > 0) && (
            <View className='ops'>
              {voucherOk && (
                <Text className='btn btn--ghost btn--small' onClick={openVoucher}>
                  {t('核销团购券')}
                </Text>
              )}
              {adjustOptions.length > 0 && (
                <Text className='btn btn--ghost btn--small' onClick={() => setMode('adjust')}>
                  {t('改价')}
                </Text>
              )}
            </View>
          )}
        </View>
      )}
      <View className={mode ? 'card' : ''}>
      {refundable && !mode && (
        <View className='actions'>
          <Button onClick={openRefund}>{t('退款')}</Button>
        </View>
      )}
      {mode === 'voucher' && vtypes[vtype] && (
        <View>
          <Picker mode='selector' range={vtypes.map((vt) => voucherText(vt, yuan))} value={vtype} onChange={(e) => setVtype(Number(e.detail.value))}>
            <View className='field'>{t('券类型：{{name}}', { name: voucherText(vtypes[vtype], yuan) })}</View>
          </Picker>
          {vtypes[vtype].kind === 'HOURS' && (
            <Picker mode='selector' range={seatLines.map((l) => l.description)} value={vseat} onChange={(e) => setVseat(Number(e.detail.value))}>
              <View className='field'>{t('抵扣玩家：{{name}}', { name: seatLines[vseat]?.description ?? t('无') })}</View>
            </Picker>
          )}
          <Input className='field' maxlength={60} placeholder={t('券码')} value={value} onInput={(e) => setValue(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={redeem}>
              {t('确认核销')}
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              {t('取消')}
            </Button>
          </View>
        </View>
      )}
      {mode === 'refund' && refundOpts && refundOpts.options[refundIdx] && (
        <View>
          <Picker
            mode='selector'
            range={refundOpts.options.map((o) => `${t(CHANNEL_TEXT[o.channel] ?? o.channel)} · ${t('可退 {{amount}}', { amount: yuan(o.refundable_fen) })}`)}
            value={refundIdx}
            onChange={(e) => {
              const i = Number(e.detail.value)
              setRefundIdx(i)
              setAmount(fenToYuan(refundOpts.options[i].suggested_fen))
            }}
          >
            <View className='field'>
              {t('退回：{{channel}} · 可退 {{amount}}', {
                channel: t(CHANNEL_TEXT[refundOpts.options[refundIdx].channel] ?? refundOpts.options[refundIdx].channel),
                amount: yuan(refundOpts.options[refundIdx].refundable_fen)
              })}
            </View>
          </Picker>
          <Text className='muted'>
            {t('参考金额 {{amount}}（{{note}}）', { amount: yuan(refundOpts.options[refundIdx].suggested_fen), note: refundOpts.options[refundIdx].note })}
          </Text>
          {!refundOpts.options[refundIdx].full_only && (
            <Input className='field' type='digit' placeholder={t('退款金额（元）')} value={amount} onInput={(e) => setAmount(e.detail.value)} />
          )}
          <Input className='field' maxlength={200} placeholder={t('原因（必填）')} value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={doRefund}>
              {t('确认退款')}
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              {t('取消')}
            </Button>
          </View>
        </View>
      )}
      {mode === 'pay' && (
        <View>
          <Picker
            mode='selector'
            range={CHANNELS.map((c) => t(c.text))}
            value={channel}
            onChange={(e) => setChannel(Number(e.detail.value))}
          >
            <View className='field'>{t('收款方式：{{name}}', { name: t(CHANNELS[channel].text) })}</View>
          </Picker>
          <Input
            className='field'
            type='digit'
            placeholder={t('金额（元）')}
            value={amount}
            onInput={(e) => setAmount(e.detail.value)}
          />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={pay}>
              {t('确认收款')}
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              {t('取消')}
            </Button>
          </View>
        </View>
      )}
      {mode === 'qr' && (
        <View className='center'>
          <View>
            <QrCode text={order.pay_url} />
          </View>
          <View className='muted'>{t('请顾客用微信扫码支付 {{amount}}', { amount: yuan(order.due_fen) })}</View>
          <Button size='mini' onClick={() => setMode(undefined)}>
            {t('收起')}
          </Button>
        </View>
      )}
      {mode === 'adjust' && (
        <View>
          <Picker
            mode='selector'
            range={adjustOptions.map((a) => t(a.text))}
            value={adjust}
            onChange={(e) => (setAdjust(Number(e.detail.value)), setValue(''))}
          >
            <View className='field'>{t('改价方式：{{name}}', { name: adjustOptions[adjust] ? t(adjustOptions[adjust].text) : '' })}</View>
          </Picker>
          {adjustOptions[adjust]?.kind === 'DISCOUNT' && (
            <Input className='field' type='number' placeholder={t('折扣（9 折填 90）')} value={value} onInput={(e) => setValue(e.detail.value)} />
          )}
          {adjustOptions[adjust]?.kind === 'ROUND_OFF' && (
            <Input className='field' type='digit' placeholder={t('抹掉的金额（元）')} value={value} onInput={(e) => setValue(e.detail.value)} />
          )}
          <Input className='field' maxlength={200} placeholder={t('原因（必填）')} value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={doAdjust}>
              {t('确认')}
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              {t('取消')}
            </Button>
          </View>
        </View>
      )}
      </View>
    </View>
  )
}
