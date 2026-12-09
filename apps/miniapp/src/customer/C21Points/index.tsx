import { Text, View } from '@tarojs/components'
import { useDidShow, useShareAppMessage } from '@tarojs/taro'
import { useState } from 'react'
import { confirm, nav, share, toast } from '@/adapters'
import QrCode from '@/components/QrCode'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { mbr, type PointsLedger, type PointsSummary, type Redemption, type Reward } from '@/services/mbr'
import { clockText, dayText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const KIND: Record<string, string> = {
  EARN_SPEND: '消费',
  EARN_VISIT: '到店',
  EARN_RATING: '评分',
  EARN_REFERRAL: '邀请好友',
  REDEEM: '兑换',
  REDEEM_RETURN: '兑换退回',
  REVERSE: '退款扣回',
  EXPIRE: '过期',
  ADJUST: '门店调整'
}
const STATUS: Record<string, { text: string; tag: string }> = {
  ISSUED: { text: '已发券', tag: 'tag--success' },
  PENDING: { text: '待领取', tag: 'tag--brand' },
  USED: { text: '已领取', tag: 'tag--success' },
  CANCELLED: { text: '已取消', tag: '' },
  EXPIRED: { text: '已过期', tag: '' }
}

/** 获得规则（只列开着的） */
function ruleLines(r: PointsSummary['rules']): string[] {
  const out: string[] = []
  if (r.spend_enabled) out.push(`消费每 1 元得 ${r.spend_per_yuan} 分（充值不算，退款扣回）`)
  if (r.visit_enabled) out.push(`每天第一次入桌得 ${r.visit_points} 分`)
  if (r.rating_enabled) out.push(`给玩过的作品打分，每款得 ${r.rating_points} 分，每天最多 ${r.rating_daily_limit} 次`)
  if (r.referral_enabled) out.push(`邀请新朋友，对方第一次消费后你得 ${r.referral_points} 分`)
  out.push(r.expiry_mode === 'NEVER' ? '积分永不过期' : r.expiry_mode === 'YEAR_END' ? '积分在获得当年的 12 月 31 日过期' : `积分在获得 ${r.expiry_months} 个月后过期，先得的先用`)
  return out
}

/** C-21 我的积分（S18，MBR-11）：余额、兑换、兑换单、明细、获得规则、邀请好友。积分只由后端计算。 */
export default function C21Points() {
  usePageView('C-21')
  const [sum, setSum] = useState<PointsSummary>()
  const [rewards, setRewards] = useState<Reward[]>([])
  const [orders, setOrders] = useState<Redemption[]>([])
  const [ledger, setLedger] = useState<PointsLedger[]>()
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const load = () => {
    mbr
      .points()
      .then((s) => {
        setSum(s)
        setError('')
      })
      .catch((e) => setError(errorText(e)))
    mbr.rewards().then(setRewards).catch(() => setRewards([]))
    mbr.redemptions().then(setOrders).catch(() => setOrders([]))
    setLedger(undefined)
  }
  useDidShow(load)

  const invitePath = sum ? `/pages/index/index?ref=${sum.invite_code}` : ''
  useShareAppMessage(() => ({ title: '一起来玩桌游', path: invitePath }))

  if (error) return <View className='page card center error'>{error}</View>
  if (!sum) return <View className='page muted'>加载中…</View>

  const redeem = async (r: Reward) => {
    const ok = await confirm('兑换', `用 ${r.cost} 积分兑换「${r.name}」？${r.kind === 'PRODUCT' ? '兑换后到前台出示兑换码领取。' : '券会直接发到你的账户。'}`)
    if (!ok) return
    setBusy(r.id)
    try {
      const out = await mbr.redeem(r.id)
      toast(out.kind === 'COUPON' ? '已兑换，券在"我的优惠券"' : `已兑换，兑换码 ${out.code}`)
      load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy('')
    }
  }
  const cancel = async (o: Redemption) => {
    if (!(await confirm('取消兑换', `取消后 ${o.cost} 积分退回账户。确定取消吗？`))) return
    try {
      await mbr.cancelRedemption(o.id)
      toast('已取消，积分已退回')
      load()
    } catch (e) {
      toast(errorText(e))
    }
  }
  const toggleLedger = async () => {
    if (ledger) return setLedger(undefined)
    try {
      setLedger(await mbr.pointsLedger())
    } catch (e) {
      toast(errorText(e))
    }
  }
  const doShare = async () => {
    if ((await share.link(invitePath)) === 'copied') toast('邀请链接已复制，发给朋友吧')
  }

  const pending = orders.filter((o) => o.status === 'PENDING')
  return (
    <View className='page c21'>
      <View className='card c21__balance'>
        <Text className='muted'>可用积分</Text>
        <Text className='c21__value'>{sum.balance}</Text>
        <Text className='muted'>
          {sum.expiring_30d > 0 && sum.next_expire_at ? `${sum.expiring_30d} 分将在 30 天内过期（最早 ${dayText(sum.next_expire_at)}）` : '30 天内没有要过期的积分'}
        </Text>
        <View className='c21__links'>
          <Text className='btn btn--soft btn--small' onClick={() => nav.to(ROUTES.customer.C22Badges)}>
            我的徽章
          </Text>
          <Text className='btn btn--soft btn--small' onClick={toggleLedger}>
            {ledger ? '收起明细' : '积分明细'}
          </Text>
        </View>
      </View>

      {!sum.enabled && <View className='note note--warn'>门店暂未开放积分，已有积分保留。</View>}

      {ledger && (
        <View className='card'>
          <Text className='card__title'>积分明细</Text>
          {ledger.length === 0 && <Text className='muted'>暂无记录</Text>}
          {ledger.map((e) => (
            <View key={e.id} className='row'>
              <Text className='muted'>
                {dayText(e.created_at)} {clockText(e.created_at)} {KIND[e.kind] ?? e.kind}
              </Text>
              <Text className={e.delta > 0 ? 'c21__plus' : ''}>{e.delta > 0 ? `+${e.delta}` : e.delta}</Text>
            </View>
          ))}
        </View>
      )}

      {pending.length > 0 && (
        <View className='card'>
          <Text className='card__title'>待领取（到前台出示兑换码）</Text>
          {pending.map((o) => (
            <View key={o.id} className='c21__order'>
              <View className='row'>
                <Text>{o.name}</Text>
                <Text className='c21__code'>{o.code}</Text>
              </View>
              <View className='row'>
                <Text className='muted'>{o.expires_at ? `${dayText(o.expires_at)} 前领取，过期积分自动退回` : ''}</Text>
                <Text className='muted' onClick={() => cancel(o)}>
                  取消
                </Text>
              </View>
            </View>
          ))}
        </View>
      )}

      <View className='sec'>
        <Text className='sec__title'>积分兑换</Text>
      </View>
      {rewards.length === 0 && <View className='card muted'>暂时没有可兑换的礼品</View>}
      {rewards.map((r) => {
        const short = sum.balance < r.cost
        const soldOut = r.stock !== null && r.stock !== undefined && r.stock <= 0
        return (
          <View key={r.id} className='card row'>
            <View className='c21__reward'>
              <Text>{r.name}</Text>
              <Text className='muted'>
                {r.kind === 'COUPON' ? '优惠券，兑换后直接到账' : '到店领取'}
                {r.per_user_limit ? ` · 每人限 ${r.per_user_limit} 次` : ''}
                {r.stock !== null && r.stock !== undefined ? ` · 剩 ${r.stock}` : ''}
              </Text>
            </View>
            <View className='c21__cost'>
              <Text className='c21__cost-value'>{r.cost} 分</Text>
              <Text
                className={`btn btn--small ${short || soldOut || !sum.enabled ? 'btn--disabled' : 'btn--primary'}`}
                onClick={() => !short && !soldOut && sum.enabled && !busy && redeem(r)}
              >
                {soldOut ? '已兑完' : short ? '积分不足' : '兑换'}
              </Text>
            </View>
          </View>
        )
      })}

      {orders.filter((o) => o.status !== 'PENDING').length > 0 && (
        <View className='card'>
          <Text className='card__title'>兑换记录</Text>
          {orders
            .filter((o) => o.status !== 'PENDING')
            .map((o) => (
              <View key={o.id} className='row'>
                <Text className='muted'>
                  {dayText(o.created_at)} {o.name} · {o.cost} 分
                </Text>
                <Text className={`tag ${STATUS[o.status]?.tag ?? ''}`}>{STATUS[o.status]?.text ?? o.status}</Text>
              </View>
            ))}
        </View>
      )}

      {sum.enabled && sum.rules.referral_enabled && (
        <View className='card c21__invite'>
          <Text className='card__title'>邀请好友</Text>
          <Text className='muted'>朋友通过你的链接第一次登录，之后第一次消费时你得 {sum.rules.referral_points} 分</Text>
          <View className='center'>
            <QrCode text={share.url(invitePath)} size={160} />
          </View>
          <Text className='muted center'>邀请码 {sum.invite_code}</Text>
          <View className='btn btn--primary' onClick={doShare}>
            分享邀请链接
          </View>
        </View>
      )}

      <View className='card'>
        <Text className='card__title'>怎么得积分</Text>
        {ruleLines(sum.rules).map((l) => (
          <Text key={l} className='muted c21__rule'>
            · {l}
          </Text>
        ))}
      </View>
    </View>
  )
}
