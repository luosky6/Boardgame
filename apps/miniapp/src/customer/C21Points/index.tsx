import { dictTag } from '@/services/dicts'
import { dictLabel } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { useDidShow, useShareAppMessage } from '@tarojs/taro'
import { useState } from 'react'
import { confirm, nav, share, toast } from '@/adapters'
import { useT } from '@/i18n'
import PendingNote from '@/components/PendingNote'
import QrCode from '@/components/QrCode'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { t } from '@boardgame/i18n'
import { mbr, type PointsLedger, type PointsSummary, type Redemption, type Reward } from '@/services/mbr'
import { pendingOf, REDEEM_OP } from '@/services/pending'
import { useSession } from '@/hooks/useSession'
import { clockText, dayText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

/** 没收到结果的兑换（S38）：只重发 reward_id，名称和积分用来给人看 */
interface Redeeming {
  reward_id: string
  name: string
  cost: number
}

/** 获得规则（只列开着的） */
function ruleLines(r: PointsSummary['rules']): string[] {
  const out: string[] = []
  if (r.spend_enabled) out.push(t('消费每 1 元得 {{n}} 分（充值不算，退款扣回）', { n: r.spend_per_yuan }))
  if (r.visit_enabled) out.push(t('每天第一次入桌得 {{n}} 分', { n: r.visit_points }))
  if (r.rating_enabled) out.push(t('给玩过的作品打分，每款得 {{n}} 分，每天最多 {{limit}} 次', { n: r.rating_points, limit: r.rating_daily_limit }))
  if (r.referral_enabled) out.push(t('邀请新朋友，对方第一次消费后你得 {{n}} 分', { n: r.referral_points }))
  out.push(r.expiry_mode === 'NEVER' ? t('积分永不过期') : r.expiry_mode === 'YEAR_END' ? t('积分在获得当年的 12 月 31 日过期') : t('积分在获得 {{n}} 个月后过期，先得的先用', { n: r.expiry_months }))
  return out
}

/** C-21 我的积分（S18，MBR-11）：余额、兑换、兑换单、明细、获得规则、邀请好友。积分只由后端计算。 */
export default function C21Points() {
  usePageView('C-21')
  useT() // 订阅语言切换
  const { session } = useSession()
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
  useShareAppMessage(() => ({ title: t('一起来玩桌游'), path: invitePath }))

  if (error) return <View className='page card center error'>{error}</View>
  if (!sum || !session) return <View className='page muted'>{t('加载中…')}</View>

  const store = pendingOf(session.user.id)
  const unsure = store.unsure<Redeeming>(REDEEM_OP)
  const send = (b: Redeeming, key: string) => mbr.redeem(b.reward_id, key)
  const settle = async (id: string, sending: Promise<Redemption>) => {
    setBusy(id)
    try {
      const out = await sending
      toast(out.kind === 'COUPON' ? t('已兑换，券在“我的优惠券”') : t('已兑换，兑换码 {{code}}', { code: out.code }))
      load()
    } catch (e) {
      toast(store.get(REDEEM_OP) ? t('没有收到结果，请先确认') : errorText(e))
    } finally {
      setBusy('')
    }
  }
  const retry = () => {
    if (!unsure || busy || store.busy(REDEEM_OP)) return
    return settle(unsure.body.reward_id, store.retry<Redeeming, Redemption>(REDEEM_OP, send))
  }
  const drop = async () => {
    if (!unsure || busy || store.busy(REDEEM_OP)) return
    setBusy(unsure.body.reward_id) // 对话框关掉之前不能点“确认结果”
    try {
      const [now, list] = await Promise.all([mbr.points(), mbr.redemptions()])
      const content = t('后台现在的积分是 {{balance}}，“{{name}}”有 {{n}} 条兑换记录。确定后清除提示，不再兑换这一次。', {
        balance: now.balance,
        name: unsure.body.name,
        n: list.filter((o) => o.name === unsure.body.name).length
      })
      if (!(await confirm(t('不再提交'), content))) return
      store.drop(REDEEM_OP)
      load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy('')
    }
  }

  const redeem = async (r: Reward) => {
    if (store.busy(REDEEM_OP)) return toast(t('正在提交，请稍候'))
    const ok = await confirm(t('兑换'), `${t('用 {{cost}} 积分兑换「{{name}}」？', { cost: r.cost, name: r.name })}${r.kind === 'PRODUCT' ? t('兑换后到前台出示兑换码领取。') : t('券会直接发到你的账户。')}`)
    if (!ok) return
    if (store.get(REDEEM_OP)) return // 确认框打开期间别处已经提交
    return settle(r.id, store.submit<Redeeming, Redemption>(REDEEM_OP, { reward_id: r.id, name: r.name, cost: r.cost }, send))
  }
  const cancel = async (o: Redemption) => {
    if (!(await confirm(t('取消兑换'), t('取消后 {{cost}} 积分退回账户。确定取消吗？', { cost: o.cost })))) return
    try {
      await mbr.cancelRedemption(o.id)
      toast(t('已取消，积分已退回'))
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
    if ((await share.link(invitePath)) === 'copied') toast(t('邀请链接已复制，发给朋友吧'))
  }

  const pending = orders.filter((o) => o.status === 'PENDING')
  return (
    <View className='page c21'>
      <View className='card c21__balance'>
        <Text className='muted'>{t('可用积分')}</Text>
        <Text className='c21__value'>{sum.balance}</Text>
        <Text className='muted'>
          {sum.expiring_soon > 0 && sum.next_expire_at ? t('{{n}} 分将在 {{days}} 天内过期（最早 {{day}}）', { n: sum.expiring_soon, days: sum.expiring_days, day: dayText(sum.next_expire_at) }) : t('{{days}} 天内没有要过期的积分', { days: sum.expiring_days })}
        </Text>
        <View className='c21__links'>
          <Text className='btn btn--soft btn--small' onClick={() => nav.to(ROUTES.customer.C22Badges)}>
            {t('我的徽章')}
          </Text>
          <Text className='btn btn--soft btn--small' onClick={toggleLedger}>
            {ledger ? t('收起明细') : t('积分明细')}
          </Text>
        </View>
      </View>

      {!sum.enabled && <View className='note note--warn'>{t('门店暂未开放积分，已有积分保留。')}</View>}

      {ledger && (
        <View className='card'>
          <Text className='card__title'>{t('积分明细')}</Text>
          {ledger.length === 0 && <Text className='muted'>{t('暂无记录')}</Text>}
          {ledger.map((e) => (
            <View key={e.id} className='row'>
              <Text className='muted'>
                {dayText(e.created_at)} {clockText(e.created_at)} {dictLabel('mbr.points_kind', e.kind)}
              </Text>
              <Text className={e.delta > 0 ? 'c21__plus' : ''}>{e.delta > 0 ? `+${e.delta}` : e.delta}</Text>
            </View>
          ))}
        </View>
      )}

      {pending.length > 0 && (
        <View className='card'>
          <Text className='card__title'>{t('待领取（到前台出示兑换码）')}</Text>
          {pending.map((o) => (
            <View key={o.id} className='c21__order'>
              <View className='row'>
                <Text>{o.name}</Text>
                <Text className='c21__code'>{o.code}</Text>
              </View>
              <View className='row'>
                <Text className='muted'>{o.expires_at ? t('{{day}} 前领取，过期积分自动退回', { day: dayText(o.expires_at) }) : ''}</Text>
                <Text className='muted' onClick={() => cancel(o)}>
                  {t('取消')}
                </Text>
              </View>
            </View>
          ))}
        </View>
      )}

      <View className='sec'>
        <Text className='sec__title'>{t('积分兑换')}</Text>
      </View>
      {unsure && (
        <PendingNote text={t('用 {{cost}} 积分兑换「{{name}}」', { cost: unsure.body.cost, name: unsure.body.name })} at={unsure.at} busy={!!busy} onRetry={retry} onDrop={drop} />
      )}
      {rewards.length === 0 && <View className='card muted'>{t('暂时没有可兑换的礼品')}</View>}
      {rewards.map((r) => {
        const short = sum.balance < r.cost
        const soldOut = r.stock !== null && r.stock !== undefined && r.stock <= 0
        return (
          <View key={r.id} className='card row'>
            <View className='c21__reward'>
              <Text>{r.name}</Text>
              <Text className='muted'>
                {r.kind === 'COUPON' ? t('优惠券，兑换后直接到账') : t('到店领取')}
                {r.per_user_limit ? ` · ${t('每人限 {{n}} 次', { n: r.per_user_limit })}` : ''}
                {r.stock !== null && r.stock !== undefined ? ` · ${t('剩 {{n}}', { n: r.stock })}` : ''}
              </Text>
            </View>
            <View className='c21__cost'>
              <Text className='c21__cost-value'>{t('{{n}} 分', { n: r.cost })}</Text>
              <Text
                className={`btn btn--small ${short || soldOut || unsure || !sum.enabled ? 'btn--disabled' : 'btn--primary'}`}
                onClick={() => !short && !soldOut && !unsure && sum.enabled && !busy && redeem(r)}
              >
                {soldOut ? t('已兑完') : short ? t('积分不足') : t('兑换')}
              </Text>
            </View>
          </View>
        )
      })}

      {orders.filter((o) => o.status !== 'PENDING').length > 0 && (
        <View className='card'>
          <Text className='card__title'>{t('兑换记录')}</Text>
          {orders
            .filter((o) => o.status !== 'PENDING')
            .map((o) => (
              <View key={o.id} className='row'>
                <Text className='muted'>
                  {dayText(o.created_at)} {o.name} · {t('{{n}} 分', { n: o.cost })}
                </Text>
                <Text className={dictTag('mbr.redemption_status', o.status)}>{dictLabel('mbr.redemption_status', o.status)}</Text>
              </View>
            ))}
        </View>
      )}

      {sum.enabled && sum.rules.referral_enabled && (
        <View className='card c21__invite'>
          <Text className='card__title'>{t('邀请好友')}</Text>
          <Text className='muted'>{t('朋友通过你的链接第一次登录，之后第一次消费时你得 {{n}} 分', { n: sum.rules.referral_points })}</Text>
          <View className='center'>
            <QrCode text={share.url(invitePath)} size={160} />
          </View>
          <Text className='muted center'>{t('邀请码 {{code}}', { code: sum.invite_code })}</Text>
          <View className='btn btn--primary' onClick={doShare}>
            {t('分享邀请链接')}
          </View>
        </View>
      )}

      <View className='card'>
        <Text className='card__title'>{t('怎么得积分')}</Text>
        {ruleLines(sum.rules).map((l) => (
          <Text key={l} className='muted c21__rule'>
            · {l}
          </Text>
        ))}
      </View>
    </View>
  )
}
