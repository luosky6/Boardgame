import { Switch, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import LangSwitch from '@/components/LangSwitch'
import Icon from '@/components/Icon'
import type { IconName } from '@/components/Icon/paths'
import IdentityCodeSheet from '@/components/IdentityCodeSheet'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { toShanghai } from '@boardgame/i18n'
import { fmtMonthDay, useT } from '@/i18n'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { deletionReasons } from '@/services/reasons'
import { homeOf, isManager, setMode, switchMode } from '@/services/mode'
import { scanAndOpen } from '@/services/scanOpen'
import { displayName, logout, setCachedUser, type MeOut } from '@/services/session'
import { dat } from '@/services/dat'
import { mbr, type Ledger, type MemberPanel } from '@/services/mbr'
import { ledgerTypeText } from '@/services/memberText'
import { clockText, dayText } from '@/services/timer'
import { txn, type UserDebts } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

/** C-11 我的：资料、会员卡与储值（S5b）、积分与徽章入口（S18，门店开了积分或有余额时显示）、欠款（S5a）、会员码（S14a 弹层）、隐私设置、注销、退出登录。S14c：头像头部、三格数据、深色会员码卡、报告卡、菜单列表。 */
export default function C11Me() {
  usePageView('C-11')
  const { t } = useT()
  const { session, setSession } = useSession()
  const [showCode, setShowCode] = useState(false)
  const [debts, setDebts] = useState<UserDebts>()
  const [member, setMember] = useState<MemberPanel>()
  const [ledger, setLedger] = useState<Ledger[]>()
  const [coupons, setCoupons] = useState<number>()
  const [monthVisits, setMonthVisits] = useState<number>()
  const [points, setPoints] = useState<{ balance: number; badges: number }>()

  useDidShow(() => {
    if (!session) return
    loadAll()
  })
  useEffect(() => {
    if (!session) return
    loadAll()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session])

  const loadAll = () => {
    txn.myDebts().then(setDebts).catch(() => setDebts(undefined))
    mbr.me().then(setMember).catch(() => setMember(undefined))
    txn
      .myCoupons()
      .then((cs) => setCoupons(cs.filter((c) => c.status === 'AVAILABLE' && !c.expired).length))
      .catch(() => setCoupons(undefined))
    Promise.all([mbr.points(), mbr.badges()])
      .then(([p, b]) => setPoints(p.enabled || p.balance ? { balance: p.balance, badges: b.filter((x) => x.awarded_at).length } : undefined))
      .catch(() => setPoints(undefined))
    // 本月按上海时区算
    const month = toShanghai(Date.now()).toISOString().slice(0, 7)
    dat
      .myStats()
      .then((st) => setMonthVisits(st.months.find((m) => m.month.startsWith(month))?.visits ?? 0))
      .catch(() => setMonthVisits(undefined))
  }

  const toggleLedger = async () => {
    if (ledger) return setLedger(undefined)
    try {
      setLedger(await mbr.myLedger())
    } catch (e) {
      toast(errorText(e))
    }
  }

  if (!session) return <View className='page' />
  const user = session.user

  const togglePrivacy = async (value: boolean) => {
    try {
      const u = await call<MeOut>('/api/v1/iam/me', {
        method: 'PATCH',
        body: {
          nickname: user.nickname ?? null,
          avatar_url: user.avatar_url ?? null,
          show_in_companions: value,
          version: user.version
        }
      })
      setCachedUser(u)
      setSession({ ...session, user: u })
    } catch (e) {
      toast(errorText(e))
    }
  }

  const deleteAccount = async () => {
    const ok = await confirm(t('注销账号'), t('注销后资料会被清除、无法恢复，账务记录按规定匿名保留。确定注销吗？'))
    if (!ok) return
    try {
      await call('/api/v1/iam/me/deletion', { method: 'POST' })
      await logout()
      toast(t('账号已注销'))
      nav.reLaunch(ROUTES.customer.C15Login)
    } catch (e) {
      if (e instanceof ApiError && e.code === 'IAM_DELETION_BLOCKED') {
        const reasons = deletionReasons(e.details)
        await confirm(t('暂时不能注销'), reasons.join('\n') || errorText(e))
      } else toast(errorText(e))
    }
  }

  const doLogout = async () => {
    await logout()
    nav.reLaunch(ROUTES.customer.C15Login)
  }

  const validCards = member?.memberships.filter((m) => m.state === 'VALID') ?? []
  // 定稿 C-11：线性图标 + 名称 + 箭头，顺序同定稿（优惠券从统计卡进入）
  const menu: { text: string; icon: IconName; url: string; extra?: string }[] = [
    { text: t('会员中心'), icon: 'card', url: ROUTES.customer.C12Member },
    ...(points ? [{ text: t('积分与徽章'), icon: 'star' as IconName, url: ROUTES.customer.C21Points, extra: t('{{points}} 分 · {{badges}} 枚徽章', { points: points.balance, badges: points.badges }) }] : []),
    { text: t('我的账单'), icon: 'wallet', url: ROUTES.customer.C13Bills },
    { text: t('想玩清单'), icon: 'heart', url: ROUTES.customer.C04Wishlist },
    { text: t('我的租借'), icon: 'box', url: ROUTES.customer.C17Rentals },
    { text: t('我的对局'), icon: 'chart', url: ROUTES.customer.C18Matches },
    { text: t('设置与隐私'), icon: 'shield', url: ROUTES.customer.C15Login }
  ]

  return (
    <View className='page c11'>
      <View className='c11__head' onClick={() => nav.to(ROUTES.customer.C15Login)}>
        <View className='c11__avatar'>{displayName(user).slice(0, 1)}</View>
        <View className='c11__who'>
          <Text className='c11__name'>{displayName(user)}</Text>
          <View className='c11__tags'>
            {validCards.length > 0 ? (
              validCards.map((m) => (
                <Text key={m.id} className='tag tag--brand'>
                  {t('{{name}} · {{date}} 到期', { name: m.product_name, date: fmtMonthDay(m.valid_to_day) })}
                </Text>
              ))
            ) : (
              <Text className='tag'>{t('普通用户')}</Text>
            )}
          </View>
        </View>
      </View>

      <View className='card c11__stats'>
        <View className='c11__stat' onClick={toggleLedger}>
          <Text className='c11__stat-value'>{member ? yuan(member.wallet.total_fen) : '—'}</Text>
          <Text className='muted'>{t('储值余额')}</Text>
        </View>
        <View className='c11__stat' onClick={() => nav.to(ROUTES.customer.C16Coupons)}>
          <Text className='c11__stat-value'>{coupons === undefined ? '—' : t('{{n}} 张', { n: coupons })}</Text>
          <Text className='muted'>{t('优惠券')}</Text>
        </View>
        <View className='c11__stat' onClick={() => nav.to(ROUTES.customer.C14Data)}>
          <Text className='c11__stat-value'>{monthVisits === undefined ? '—' : t('{{n}} 次', { n: monthVisits })}</Text>
          <Text className='muted'>{t('本月到店')}</Text>
        </View>
      </View>

      {ledger && (
        <View className='card'>
          <View className='row' onClick={toggleLedger}>
            <Text className='card__title'>{t('储值流水')}</Text>
            <Text className='muted'>
              {member && member.wallet.bonus_fen > 0 ? `${t('含赠送 {{amount}}', { amount: yuan(member.wallet.bonus_fen) })} · ` : ''}
              {t('收起')}
            </Text>
          </View>
          {ledger.length === 0 && <Text className='muted'>{t('暂无流水')}</Text>}
          {ledger.map((e) => (
            <View key={e.id} className='row'>
              <Text className='muted'>
                {dayText(e.created_at)} {clockText(e.created_at)} {ledgerTypeText(e.type, e.bucket)}
              </Text>
              <Text>{yuan(e.amount_fen)}</Text>
            </View>
          ))}
        </View>
      )}

      <View className='c11__code' onClick={() => setShowCode(true)}>
        <View className='c11__code-body'>
          <Text className='c11__code-title'>{t('出示会员码')}</Text>
          <Text className='c11__code-sub'>{t('入桌绑定、结账扣储值时给店员扫')}</Text>
        </View>
        <View className='c11__code-icon'>
          <Icon name='qr' size={48} />
        </View>
      </View>

      {debts && debts.orders.length > 0 && (
        <View className='card c11__debt'>
          <Text className='card__title error'>{t('未补缴的欠款 {{amount}}', { amount: yuan(debts.total_due_fen) })}</Text>
          <View className='muted'>{t('补缴前不能入桌、预约或参加组局。')}</View>
          {debts.orders.map((o) => (
            <View key={o.id} className='row' onClick={() => nav.to(`${ROUTES.customer.C07Pay}?code=${o.pay_code}`)}>
              <Text>
                {o.business_day} · {o.code}
              </Text>
              <Text className='error'>{t('{{amount}} 去补缴 ›', { amount: yuan(o.total_fen - o.paid_fen) })}</Text>
            </View>
          ))}
        </View>
      )}

      <View className='card c11__report' onClick={() => nav.to(ROUTES.customer.C14Data)}>
        <View className='c11__report-body'>
          <Text className='card__title'>{t('个人数据')}</Text>
          <Text className='muted'>{t('游玩时长、玩过的桌游、月度报告')}</Text>
        </View>
        <Text className='btn btn--primary btn--small'>{t('看看')}</Text>
      </View>

      <View className='card c11__menu'>
        {menu.map((m) => (
          <View key={m.text} className='c11__item' onClick={() => nav.to(m.url)}>
            <Icon name={m.icon} size={36} />
            <Text className='c11__item-text'>{m.text}</Text>
            {m.extra && <Text className='muted'>{m.extra}</Text>}
            <Icon name='chev' size={28} />
          </View>
        ))}
        <View className='c11__item' onClick={() => scanAndOpen(!!session.staff)}>
          <Icon name='scan' size={36} />
          <Text className='c11__item-text'>{t('扫一扫')}</Text>
          <Icon name='chev' size={28} />
        </View>
        {session.staff && (
          <View
            className='c11__item'
            onClick={() => {
              setMode('staff')
              nav.reLaunch(homeOf('staff'))
            }}
          >
            <Icon name='user' size={36} />
            <Text className='c11__item-text'>{t('切换到店员模式')}</Text>
            <Icon name='chev' size={28} />
          </View>
        )}
        {isManager(session.staff) && (
          <View className='c11__item' onClick={() => switchMode('manager')}>
            <Icon name='chart' size={36} />
            <Text className='c11__item-text'>{t('切换到店长模式')}</Text>
            <Icon name='chev' size={28} />
          </View>
        )}
        <LangSwitch className='c11__item' textClassName='c11__item-text' />
      </View>

      <View className='card'>
        <View className='row'>
          <Text>{t('允许出现在别人的同伴列表中')}</Text>
          <Switch checked={user.show_in_companions} onChange={(e) => togglePrivacy(e.detail.value)} />
        </View>
      </View>

      <View className='btn btn--ghost' onClick={doLogout}>
        {t('退出登录')}
      </View>
      <View className='c11__delete' onClick={deleteAccount}>
        {t('注销账号')}
      </View>
      <IdentityCodeSheet open={showCode} onClose={() => setShowCode(false)} />
      <TabBar tabs={CUSTOMER_TABS} current={ROUTES.customer.C11Me} />
    </View>
  )
}
