import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { confirm, scan, toast } from '@/adapters'
import QrCode from '@/components/QrCode'
import { errorText } from '@/services/api'
import { fenToYuan, remainText, yuan, yuanToFen } from '@/services/money'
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
 * 登记线下收款、出示订单码（顾客扫码到 C-07 支付）、扫会员码扣储值（S5b）、打折抹零免单。金额全部由后端计算。
 */
export default function OrderPanel({ order, can, offset, onChanged }: Props) {
  const [now, setNow] = useState(() => Date.now() + offset)
  const [mode, setMode] = useState<'pay' | 'qr' | 'adjust'>()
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
    <View className='card'>
      <View className='row'>
        <Text className='card__title'>订单 {order.code}</Text>
        <Text className={order.status === 'PAID' ? '' : 'error'}>{ORDER_STATUS[order.status] ?? order.status}</Text>
      </View>
      {order.lines.map((l) => (
        <View key={l.id} className='row'>
          <Text>{l.description}</Text>
          <Text>{yuan(l.amount_fen)}</Text>
        </View>
      ))}
      <View className='row'>
        <Text>合计</Text>
        <Text className='card__title'>{yuan(order.total_fen)}</Text>
      </View>
      {order.paid_fen > 0 && (
        <View className='row'>
          <Text className='muted'>已付（{order.payments.length} 笔）</Text>
          <Text className='muted'>{yuan(order.paid_fen)}</Text>
        </View>
      )}
      {payable && (
        <View className='row'>
          <Text>未付</Text>
          <Text className='error'>{yuan(order.due_fen)}</Text>
        </View>
      )}
      {payable && order.wallet_price_fen < order.due_fen && (
        <View className='row'>
          <Text className='muted'>储值支付价</Text>
          <Text className='muted'>{yuan(order.wallet_price_fen)}</Text>
        </View>
      )}
      {order.status === 'QUOTED' && order.paid_fen === 0 && (
        <Text className={expired ? 'error' : 'muted'}>{expired ? '报价已过期，请重新报价' : `报价保留 ${remain}`}</Text>
      )}
      {order.payment_in_progress && <Text className='muted'>顾客正在线上支付…</Text>}
      {order.overpaid && <Text className='error'>订单作废后收到付款（多收），请到后台处理</Text>}

      {payable && !expired && !mode && (
        <View className='actions'>
          {can('txn.payment.offline') && (
            <Button type='primary' onClick={() => (setMode('pay'), setAmount(fenToYuan(order.due_fen)))}>
              登记线下收款
            </Button>
          )}
          <Button onClick={() => setMode('qr')}>出示订单码（顾客扫码支付）</Button>
          {can('txn.payment.offline') && order.source_type !== 'TOPUP' && (
            <Button loading={busy || undefined} onClick={walletPay}>
              扫会员码扣储值
            </Button>
          )}
          {adjustOptions.length > 0 && <Button onClick={() => setMode('adjust')}>改价</Button>}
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
  )
}
