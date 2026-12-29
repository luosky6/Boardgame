import { dictTag } from '@/services/dicts'
import { dictLabel } from '@boardgame/labels'
import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { confirm, scan, toast } from '@/adapters'
import Icon from '@/components/Icon'
import PendingNote from '@/components/PendingNote'
import QrCode from '@/components/QrCode'
import { N_, tt, useT } from '@/i18n'
import { errorText } from '@/services/api'
import { lineText } from '@/services/orderLine'
import { fenToYuan, remainText, yuan, yuanToFen } from '@/services/money'
import { payOp, pendingOf } from '@/services/pending'
import { shop, voucherText, type RefundOptions, type VoucherType } from '@/services/shop'
import { txn, type AdjustKind, type OfflineBody, type Order } from '@/services/txn'

interface Props {
  order: Order
  can: (perm: string) => boolean
  /** 登录的店员；没收到结果的收款按店员分开存（S37） */
  userId?: string
  /** 服务端时间 − 本机时间 */
  offset: number
  /** 收款、改价成功后（返回最新订单） */
  onChanged: (order: Order) => void
}

const CHANNELS = ['CASH', 'OTHER_OFFLINE'] as const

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
export default function OrderPanel({ order, can, userId, offset, onChanged }: Props) {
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

  // 上一次收款没收到结果时，先确认再收下一笔（S37）
  const op = payOp(order.id)
  const store = userId ? pendingOf(userId) : undefined
  const unsure = store?.unsure<OfflineBody>(op)

  const payable = order.status === 'QUOTED' || order.status === 'OUTSTANDING'
  const remain = remainText(order.quote_expires_at, now)
  const expired = order.status === 'QUOTED' && order.paid_fen === 0 && !!order.quote_expires_at && !remain
  const adjustOptions = ADJUSTS.filter((a) => can(a.perm))
  const seatLines = order.lines.filter((l) => l.kind === 'SEAT_TIME' && l.ref_id)
  const voucherOk = ['CHECKOUT', 'SEAT_DEBT', 'PRODUCT'].includes(order.source_type) && can('txn.voucher.redeem')
  const refundable = (order.status === 'PAID' || order.overpaid) && order.refunded_fen < order.paid_fen && can('txn.refund')

  const run = async (fn: () => Promise<Order>, done: string | ((o: Order) => string)) => {
    setBusy(true)
    try {
      const out = await fn()
      toast(typeof done === 'string' ? done : done(out))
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
    if (!store) return
    if (store.busy(op)) return toast(t('正在登记，请稍候'))
    return settle(store.submit<OfflineBody, Order>(op, { channel: CHANNELS[channel], amount_fen: fen }, sendPay))
  }

  const sendPay = (body: OfflineBody, key: string) => txn.offline(order.id, body, key)

  const settle = async (sending: Promise<Order>, retry = false) => {
    setBusy(true)
    try {
      const out = await sending
      toast(t('已登记收款'))
      setMode(undefined)
      // 重试取回的是第一次的结果，订单之后可能又变了
      onChanged(retry ? await txn.order(order.id).catch(() => out) : out)
    } catch (e) {
      if (store?.get(op)) {
        setMode(undefined)
        toast(t('没有收到结果，请先确认'))
      } else toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const retryPay = () => {
    if (!store || busy || store.busy(op)) return
    return settle(store.retry<OfflineBody, Order>(op, sendPay), true)
  }

  const dropPay = async () => {
    if (!store || !unsure || busy || store.busy(op)) return
    setBusy(true) // 对话框关掉之前不能点“确认结果”
    try {
      const latest = await txn.order(order.id)
      onChanged(latest)
      const content = t('后台现在记录已付 {{paid}}、待收 {{due}}。确定后清除提示，不再登记这笔 {{amount}}。', {
        paid: yuan(latest.paid_fen),
        due: yuan(latest.due_fen),
        amount: yuan(unsure.body.amount_fen)
      })
      if (!(await confirm(t('不再登记'), content))) return
      store.drop(op)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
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
    if (!(await confirm(t('退款'), t('退回{{channel}} {{amount}}？退款后不能撤销。', { channel: dictLabel('txn.pay_channel', opt.channel), amount: yuan(fen) })))) return
    await run(() => shop.refund(order.id, { payment_id: opt.payment_id, amount_fen: fen, reason: reason.trim() }), (o) =>
      // 线上退款可能要等平台处理，失败会进异常中心
      o.refunds.some((r) => r.payment_id === opt.payment_id && r.status === 'PENDING') ? t('退款已提交，处理中') : t('已退款')
    )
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
          <Text className={dictTag('txn.order_status', order.status)}>{dictLabel('txn.order_status', order.status)}</Text>
        </View>
        {order.lines.map((l) => (
          <View key={l.id} className='kv'>
            <Text className='kv__k'>{lineText(l, { duration: true })}</Text>
            <Text className={`kv__v ${l.amount_fen < 0 ? 'price-off' : ''}`}>{l.amount_fen < 0 ? `−${yuan(-l.amount_fen)}` : yuan(l.amount_fen)}</Text>
          </View>
        ))}
        {order.payments.map((p) => (
          <View key={p.id} className='kv'>
            <Text className='kv__k'>{t('已付')} · {dictLabel('txn.pay_channel', p.channel)}</Text>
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
              {t('退款')} · {dictLabel('txn.pay_channel', r.channel)}
              {r.status === 'SUCCEEDED' ? '' : t('（{{status}}）', { status: dictLabel('txn.refund_status', r.status) })}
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

      {unsure && (
        <PendingNote
          text={`${dictLabel('txn.pay_channel', unsure.body.channel)} ${yuan(unsure.body.amount_fen)}`}
          at={unsure.at}
          busy={busy}
          onRetry={retryPay}
          onDrop={dropPay}
        />
      )}
      {payable && !expired && !mode && !unsure && (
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
            <Picker mode='selector' range={seatLines.map((l) => lineText(l))} value={vseat} onChange={(e) => setVseat(Number(e.detail.value))}>
              <View className='field'>{t('抵扣玩家：{{name}}', { name: seatLines[vseat] ? lineText(seatLines[vseat]) : t('无') })}</View>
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
            range={refundOpts.options.map((o) => `${dictLabel('txn.pay_channel', o.channel)} · ${t('可退 {{amount}}', { amount: yuan(o.refundable_fen) })}`)}
            value={refundIdx}
            onChange={(e) => {
              const i = Number(e.detail.value)
              setRefundIdx(i)
              setAmount(fenToYuan(refundOpts.options[i].suggested_fen))
            }}
          >
            <View className='field'>
              {t('退回：{{channel}} · 可退 {{amount}}', {
                channel: dictLabel('txn.pay_channel', refundOpts.options[refundIdx].channel),
                amount: yuan(refundOpts.options[refundIdx].refundable_fen)
              })}
            </View>
          </Picker>
          <Text className='muted'>
            {t('参考金额 {{amount}}（{{note}}）', { amount: yuan(refundOpts.options[refundIdx].suggested_fen), note: tt(refundOpts.options[refundIdx].note) })}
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
            range={CHANNELS.map((c) => dictLabel('txn.pay_channel', c))}
            value={channel}
            onChange={(e) => setChannel(Number(e.detail.value))}
          >
            <View className='field'>{t('收款方式：{{name}}', { name: dictLabel('txn.pay_channel', CHANNELS[channel]) })}</View>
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
