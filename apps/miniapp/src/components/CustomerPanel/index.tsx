import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { mbr, type MemberPanel, type Product, type WalletSettings } from '@/services/mbr'
import { benefitText, defaultStudentValidTo, membershipStateText } from '@/services/memberText'
import { yuan } from '@/services/money'
import { txn, type Order, type UserDebts } from '@/services/txn'

interface Props {
  panel: MemberPanel
  debts?: UserDebts
  can: (perm: string) => boolean
  onChanged: (panel: MemberPanel) => void
  onClose: () => void
}

/**
 * S-07 扫顾客会员码后的顾客面板（S5b spec §3、§4.2、§4.3）：会员卡、储值余额、学生资格（核验 / 撤销）、
 * 欠款；替顾客下会员卡 / 充值订单，下单后到订单页收款。扫码只识别身份，所有操作都要店员点确认。
 */
export default function CustomerPanel({ panel, debts, can, onChanged, onClose }: Props) {
  const [products, setProducts] = useState<Product[]>([])
  const [settings, setSettings] = useState<WalletSettings>()
  const [mode, setMode] = useState<'student' | 'revoke' | 'sell'>()
  const [validTo, setValidTo] = useState(() => defaultStudentValidTo(panel.business_day))
  const [reason, setReason] = useState('')
  const [pick, setPick] = useState(0)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    Promise.all([mbr.products(), mbr.walletSettings()])
      .then(([p, s]) => (setProducts(p), setSettings(s)))
      .catch((e) => toast(errorText(e)))
  }, [])

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true)
    try {
      await fn()
      toast(done)
      setMode(undefined)
      setReason('')
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const verify = () =>
    run(async () => {
      const student = await mbr.verifyStudent(panel.user_id, validTo)
      onChanged({ ...panel, student })
    }, '已登记学生资格')

  const revoke = () => {
    if (!reason.trim()) return toast('请填写原因')
    const id = panel.student.id
    if (!id) return
    return run(async () => {
      const student = await mbr.revokeStudent(id, reason.trim())
      onChanged({ ...panel, student })
    }, '已撤销')
  }

  const options: Array<{ text: string; make: () => Promise<Order> }> = [
    ...products.map((p) => ({
      text: `会员卡：${p.name} ${yuan(p.price_fen)}`,
      make: () => txn.membershipOrder(p.id, panel.user_id)
    })),
    ...(settings?.tiers ?? []).map((t) => ({
      text: `充值 ${yuan(t.amount_fen)}${t.bonus_fen ? ` 送 ${yuan(t.bonus_fen)}` : ''}`,
      make: () => txn.topupOrder(t.amount_fen, panel.user_id)
    }))
  ]

  const sell = async () => {
    const o = options[pick]
    if (!o || !(await confirm('替顾客下单', o.text))) return
    setBusy(true)
    try {
      const order = await o.make()
      setMode(undefined)
      nav.to(`${ROUTES.staff.S07Checkout}?order=${order.id}`)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const st = panel.student
  return (
    <View className='card'>
      <View className='row'>
        <Text className='card__title'>{panel.nickname || panel.user_code}</Text>
        <Text className='muted'>{panel.user_code}</Text>
      </View>
      {panel.memberships.length === 0 && <Text className='muted'>没有有效的会员卡</Text>}
      {panel.memberships.map((m) => (
        <View key={m.id}>
          <View className='row'>
            <Text>{m.product_name}</Text>
            <Text className={m.state === 'VALID' ? '' : 'muted'}>
              {membershipStateText(m.state)} · 至 {m.valid_to_day}
            </Text>
          </View>
          <Text className='muted'>{benefitText(m.benefit)}</Text>
        </View>
      ))}
      <View className='row'>
        <Text>储值余额</Text>
        <Text>
          {yuan(panel.wallet.total_fen)}
          {panel.wallet.bonus_fen ? `（含赠送 ${yuan(panel.wallet.bonus_fen)}）` : ''}
        </Text>
      </View>
      <View className='row'>
        <Text>学生资格</Text>
        <Text className={st.valid ? '' : 'muted'}>
          {st.valid ? `有效至 ${st.valid_to}` : st.valid_to ? `已过期（${st.valid_to}）` : '未核验'}
        </Text>
      </View>
      {debts && debts.orders.length > 0 && (
        <View>
          <Text className='error'>欠款 {yuan(debts.total_due_fen)}</Text>
          {debts.orders.map((o) => (
            <View key={o.id} className='row' onClick={() => nav.to(`${ROUTES.staff.S07Checkout}?order=${o.id}`)}>
              <Text>
                {o.code} · {o.business_day}
              </Text>
              <Text className='error'>{yuan(o.total_fen - o.paid_fen)} 去收款 ›</Text>
            </View>
          ))}
        </View>
      )}

      {!mode && (
        <View className='actions'>
          {can('mbr.student.verify') && (
            <Button size='mini' onClick={() => setMode('student')}>
              核验学生证
            </Button>
          )}
          {can('mbr.student.verify') && st.valid && (
            <Button size='mini' onClick={() => setMode('revoke')}>
              撤销学生资格
            </Button>
          )}
          {can('txn.payment.offline') && options.length > 0 && (
            <Button size='mini' type='primary' onClick={() => setMode('sell')}>
              办卡 / 充值
            </Button>
          )}
          <Button size='mini' onClick={onClose}>
            收起
          </Button>
        </View>
      )}
      {mode === 'student' && (
        <View>
          <Text className='muted'>当面查看学生证后确认。系统不保存证件照片或号码。</Text>
          <Input className='field' placeholder='有效期至（YYYY-MM-DD）' value={validTo} onInput={(e) => setValidTo(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={verify}>
              核验通过
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              取消
            </Button>
          </View>
        </View>
      )}
      {mode === 'revoke' && (
        <View>
          <Input className='field' maxlength={200} placeholder='原因（必填）' value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='warn' loading={busy || undefined} onClick={revoke}>
              撤销
            </Button>
            <Button size='mini' onClick={() => setMode(undefined)}>
              取消
            </Button>
          </View>
        </View>
      )}
      {mode === 'sell' && (
        <View>
          <Picker mode='selector' range={options.map((o) => o.text)} value={pick} onChange={(e) => setPick(Number(e.detail.value))}>
            <View className='field'>{options[pick]?.text}</View>
          </Picker>
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} onClick={sell}>
              下单并去收款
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
