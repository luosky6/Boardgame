import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { confirm, scan, toast } from '@/adapters'
import Icon from '@/components/Icon'
import QrCode from '@/components/QrCode'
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
  { value: 'CASH', text: '现金' },
  { value: 'OTHER_OFFLINE', text: '店内收款码 / 其他' }
] as const

const ADJUSTS: Array<{ kind: AdjustKind; text: string; perm: string }> = [
  { kind: 'DISCOUNT', text: '打折', perm: 'txn.discount' },
  { kind: 'ROUND_OFF', text: '抹零', perm: 'txn.discount' },
  { kind: 'WAIVE', text: '免单', perm: 'txn.waive' }
]

/**
 * 订单明细与收款（S-07 结账单、欠款补缴共用）：每个玩家一行、改价行、已付 / 应付；
 * 登记线下收款、出示订单码（顾客扫码到 C-07 支付）、扫会员码扣储值（S5b）、打折抹零免单；
 * 核销团购券、退款（S5c）。金额全部由后端计算。
 */
/** 明细文案里的"N 分钟"只改显示：满 1 小时写成"x 小时 y 分"（整小时只写"x 小时"） */
function durationText(text: string): string {
  return text.replace(/(\d+) 分钟/g, (_m, n: string) => {
    const total = Number(n)
    const h = Math.floor(total / 60)
    const m = total % 60
    if (h === 0) return `${m} 分`
    return m === 0 ? `${h} 小时` : `${h} 小时 ${m} 分`
  })
}

export default function OrderPanel({ order, can, offset, onChanged }: Props) {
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
    const t = setInterval(() => setNow(Date.now() + offset), 1000)
    return () => clearInterval(t)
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
    if (fen === null || fen <= 0) return toast('请输入正确的金额')
    if (fen > order.due_fen) return toast(`不能超过未付金额 ${yuan(order.due_fen)}`)
    return run(() => txn.offline(order.id, CHANNELS[channel].value, fen), '已登记收款')
  }

  /** 扫顾客动态会员码扣储值：扫码只识别身份，确认后才扣款（硬性规则 7） */
  const walletPay = async () => {
    const result = await scan.scan()
    if (!result) return
    const price = order.wallet_price_fen < order.due_fen ? `（储值价 ${yuan(order.wallet_price_fen)}）` : ''
    if (!(await confirm('扣储值', `从顾客储值扣款支付 ${yuan(order.due_fen)}${price}？余额不足时扣完余额，剩余再收。`)))
      return
    await run(() => txn.walletPay(order.id, result.value), '已扣储值')
  }

  const openVoucher = async () => {
    try {
      const list = await shop.voucherTypes()
      if (!list.length) return toast('后台还没有登记团购券类型')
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
    const t = vtypes[vtype]
    if (!t) return
    if (!value.trim()) return toast('请输入券码')
    const seat = t.kind === 'HOURS' ? seatLines[vseat]?.ref_id : null
    if (t.kind === 'HOURS' && !seat) return toast('这张订单里没有可抵扣时长的玩家')
    return run(() => shop.redeemVoucher(order.id, { voucher_type_id: t.id, code: value.trim(), seat_id: seat }), '已核销')
  }

  const openRefund = async () => {
    try {
      const opts = await shop.refundOptions(order.id)
      if (!opts.options.length) return toast('没有可退的支付')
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
    if (fen === null || fen <= 0) return toast('请输入正确的金额')
    if (fen > opt.refundable_fen) return toast(`不能超过 ${yuan(opt.refundable_fen)}`)
    if (!reason.trim()) return toast('请填写原因')
    if (!(await confirm('退款', `退回${CHANNEL_TEXT[opt.channel] ?? opt.channel} ${yuan(fen)}？退款后不能撤销。`))) return
    await run(() => shop.refund(order.id, { payment_id: opt.payment_id, amount_fen: fen, reason: reason.trim() }), '已退款')
  }

  const doAdjust = () => {
    const a = adjustOptions[adjust]
    if (!a) return
    if (!reason.trim()) return toast('请填写原因')
    if (a.kind === 'DISCOUNT') {
      const pct = Number(value)
      if (!Number.isInteger(pct) || pct < 1 || pct > 99) return toast('折扣填 1~99（例如 9 折填 90）')
      return run(() => txn.adjust(order.id, { kind: 'DISCOUNT', rate_pct: pct, reason: reason.trim() }), '已打折')
    }
    if (a.kind === 'ROUND_OFF') {
      const fen = yuanToFen(value)
      if (fen === null || fen <= 0) return toast('请输入抹零金额')
      return run(() => txn.adjust(order.id, { kind: 'ROUND_OFF', amount_fen: fen, reason: reason.trim() }), '已抹零')
    }
    return run(() => txn.adjust(order.id, { kind: 'WAIVE', reason: reason.trim() }), '已免单')
  }

  return (
    <View>
      <View className='list'>
        <View className='list__head'>
          <Text>订单 {order.code}</Text>
          <Text className={`tag ${order.status === 'PAID' ? 'tag--success' : 'tag--warning'}`}>{ORDER_STATUS[order.status] ?? order.status}</Text>
        </View>
        {order.lines.map((l) => (
          <View key={l.id} className='kv'>
            <Text className='kv__k'>{durationText(l.description)}</Text>
            <Text className={`kv__v ${l.amount_fen < 0 ? 'price-off' : ''}`}>{l.amount_fen < 0 ? `−${yuan(-l.amount_fen)}` : yuan(l.amount_fen)}</Text>
          </View>
        ))}
        {order.payments.map((p) => (
          <View key={p.id} className='kv'>
            <Text className='kv__k'>已付 · {CHANNEL_TEXT[p.channel] ?? p.channel}</Text>
            <Text className='kv__v muted'>{yuan(p.amount_fen)}</Text>
          </View>
        ))}
        {order.vouchers.map((v) => (
          <View key={v.id} className='kv'>
            <Text className='kv__k'>
              团购券 {v.platform} {v.code}
              {v.status === 'REVERSED' ? '（已撤销）' : ''}
            </Text>
            <Text className='kv__v muted'>{yuan(v.amount_fen)}</Text>
          </View>
        ))}
        {order.refunds.map((r) => (
          <View key={r.id} className='kv'>
            <Text className='kv__k error'>
              退款 · {CHANNEL_TEXT[r.channel] ?? r.channel}
              {r.status === 'SUCCEEDED' ? '' : '（处理中）'}
            </Text>
            <Text className='kv__v error'>-{yuan(r.amount_fen)}</Text>
          </View>
        ))}
        {payable && order.wallet_price_fen < order.due_fen && (
          <View className='kv'>
            <Text className='kv__k'>储值支付价</Text>
            <Text className='kv__v muted'>{yuan(order.wallet_price_fen)}</Text>
          </View>
        )}
        <View className='order-total'>
          <Text className='list__title'>{payable ? '应收' : '合计'}</Text>
          <Text className='order-total__v'>{yuan(payable ? order.due_fen : order.total_fen)}</Text>
        </View>
        {payable && order.due_fen !== order.total_fen && (
          <View className='kv'>
            <Text className='kv__k'>合计</Text>
            <Text className='kv__v'>{yuan(order.total_fen)}</Text>
          </View>
        )}
        {(order.status === 'QUOTED' && order.paid_fen === 0) || order.payment_in_progress || order.overpaid ? (
          <View style={{ paddingBottom: '12px' }}>
            {order.status === 'QUOTED' && order.paid_fen === 0 && (
              <Text className={expired ? 'error' : 'muted'}>{expired ? '报价已过期，请重新报价' : `报价保留 ${remain}`}</Text>
            )}
            {order.payment_in_progress && <Text className='muted'> · 顾客正在线上支付…</Text>}
            {order.overpaid && <Text className='error'>订单作废后收到付款（多收），请到后台处理</Text>}
          </View>
        ) : null}
      </View>

      {payable && !expired && !mode && (
        <View>
          <View className='option' onClick={() => setMode('qr')}>
            <Icon name='qr' size={36} />
            <View className='list__main'>
              <Text className='list__title'>出示订单码</Text>
              <Text className='muted'>顾客用微信扫码支付</Text>
            </View>
            <View className='option__radio' />
          </View>
          {can('txn.payment.offline') && order.source_type !== 'TOPUP' && order.wallet_cap_fen > 0 && (
            <View className='option' onClick={busy ? undefined : walletPay}>
              <Icon name='user' size={36} />
              <View className='list__main'>
                <Text className='list__title'>扫会员码扣储值</Text>
                <Text className='muted'>按储值支付价扣款</Text>
              </View>
              <View className='option__radio' />
            </View>
          )}
          {can('txn.payment.offline') && (
            <View className='option' onClick={() => (setMode('pay'), setAmount(fenToYuan(order.due_fen)))}>
              <Icon name='coin' size={36} />
              <View className='list__main'>
                <Text className='list__title'>登记线下收款</Text>
                <Text className='muted'>现金 / 店内收款码，收到后登记，记录收款人</Text>
              </View>
              <View className='option__radio' />
            </View>
          )}
          {(voucherOk || adjustOptions.length > 0) && (
            <View className='ops'>
              {voucherOk && (
                <Text className='btn btn--ghost btn--small' onClick={openVoucher}>
                  核销团购券
                </Text>
              )}
              {adjustOptions.length > 0 && (
                <Text className='btn btn--ghost btn--small' onClick={() => setMode('adjust')}>
                  改价
                </Text>
              )}
            </View>
          )}
        </View>
      )}
      <View className={mode ? 'card' : ''}>
      {refundable && !mode && (
        <View className='actions'>
          <Button onClick={openRefund}>退款</Button>
        </View>
      )}
      {mode === 'voucher' && vtypes[vtype] && (
        <View>
          <Picker mode='selector' range={vtypes.map((t) => voucherText(t, yuan))} value={vtype} onChange={(e) => setVtype(Number(e.detail.value))}>
            <View className='field'>券类型：{voucherText(vtypes[vtype], yuan)}</View>
          </Picker>
          {vtypes[vtype].kind === 'HOURS' && (
            <Picker mode='selector' range={seatLines.map((l) => l.description)} value={vseat} onChange={(e) => setVseat(Number(e.detail.value))}>
              <View className='field'>抵扣玩家：{seatLines[vseat]?.description ?? '无'}</View>
            </Picker>
          )}
          <Input className='field' maxlength={60} placeholder='券码' value={value} onInput={(e) => setValue(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={redeem}>
              确认核销
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              取消
            </Button>
          </View>
        </View>
      )}
      {mode === 'refund' && refundOpts && refundOpts.options[refundIdx] && (
        <View>
          <Picker
            mode='selector'
            range={refundOpts.options.map((o) => `${CHANNEL_TEXT[o.channel] ?? o.channel} · 可退 ${yuan(o.refundable_fen)}`)}
            value={refundIdx}
            onChange={(e) => {
              const i = Number(e.detail.value)
              setRefundIdx(i)
              setAmount(fenToYuan(refundOpts.options[i].suggested_fen))
            }}
          >
            <View className='field'>
              退回：{CHANNEL_TEXT[refundOpts.options[refundIdx].channel] ?? refundOpts.options[refundIdx].channel} · 可退{' '}
              {yuan(refundOpts.options[refundIdx].refundable_fen)}
            </View>
          </Picker>
          <Text className='muted'>
            参考金额 {yuan(refundOpts.options[refundIdx].suggested_fen)}（{refundOpts.options[refundIdx].note}）
          </Text>
          {!refundOpts.options[refundIdx].full_only && (
            <Input className='field' type='digit' placeholder='退款金额（元）' value={amount} onInput={(e) => setAmount(e.detail.value)} />
          )}
          <Input className='field' maxlength={200} placeholder='原因（必填）' value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={doRefund}>
              确认退款
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              取消
            </Button>
          </View>
        </View>
      )}
      {mode === 'pay' && (
        <View>
          <Picker
            mode='selector'
            range={CHANNELS.map((c) => c.text)}
            value={channel}
            onChange={(e) => setChannel(Number(e.detail.value))}
          >
            <View className='field'>收款方式：{CHANNELS[channel].text}</View>
          </Picker>
          <Input
            className='field'
            type='digit'
            placeholder='金额（元）'
            value={amount}
            onInput={(e) => setAmount(e.detail.value)}
          />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={pay}>
              确认收款
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              取消
            </Button>
          </View>
        </View>
      )}
      {mode === 'qr' && (
        <View className='center'>
          <View>
            <QrCode text={order.pay_url} />
          </View>
          <View className='muted'>请顾客用微信扫码支付 {yuan(order.due_fen)}</View>
          <Button size='mini' onClick={() => setMode(undefined)}>
            收起
          </Button>
        </View>
      )}
      {mode === 'adjust' && (
        <View>
          <Picker
            mode='selector'
            range={adjustOptions.map((a) => a.text)}
            value={adjust}
            onChange={(e) => (setAdjust(Number(e.detail.value)), setValue(''))}
          >
            <View className='field'>改价方式：{adjustOptions[adjust]?.text}</View>
          </Picker>
          {adjustOptions[adjust]?.kind === 'DISCOUNT' && (
            <Input className='field' type='number' placeholder='折扣（9 折填 90）' value={value} onInput={(e) => setValue(e.detail.value)} />
          )}
          {adjustOptions[adjust]?.kind === 'ROUND_OFF' && (
            <Input className='field' type='digit' placeholder='抹掉的金额（元）' value={value} onInput={(e) => setValue(e.detail.value)} />
          )}
          <Input className='field' maxlength={200} placeholder='原因（必填）' value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={doAdjust}>
              确认
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              取消
            </Button>
          </View>
        </View>
      )}
      </View>
    </View>
  )
}
