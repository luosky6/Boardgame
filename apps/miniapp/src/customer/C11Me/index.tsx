import type { components } from '@boardgame/api-client'
import { Button, Switch, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import HealthBadge from '@/components/HealthBadge'
import QrCode from '@/components/QrCode'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { homeOf, setMode } from '@/services/mode'
import { scanAndOpen } from '@/services/scanOpen'
import { displayName, logout, setCachedUser, type MeOut } from '@/services/session'
import { mbr, type Ledger, type MemberPanel } from '@/services/mbr'
import { benefitText, ledgerTypeText, membershipStateText } from '@/services/memberText'
import { clockText, dayText } from '@/services/timer'
import { txn, type UserDebts } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'

type IdentityCode = components['schemas']['IdentityCodeOut']

const REFRESH_MS = 50_000 // 码 60 秒有效，提前刷新

/** C-11 我的：资料、会员卡与储值（S5b）、欠款（S5a）、身份码、隐私设置、注销、退出登录。 */
export default function C11Me() {
  usePageView('C-11')
  const { session, setSession } = useSession()
  const [code, setCode] = useState<IdentityCode | null>(null)
  const [showCode, setShowCode] = useState(false)
  const [debts, setDebts] = useState<UserDebts>()
  const [member, setMember] = useState<MemberPanel>()
  const [ledger, setLedger] = useState<Ledger[]>()

  useDidShow(() => {
    if (!session) return
    txn.myDebts().then(setDebts).catch(() => setDebts(undefined))
    mbr.me().then(setMember).catch(() => setMember(undefined))
  })
  useEffect(() => {
    if (!session) return
    txn.myDebts().then(setDebts).catch(() => setDebts(undefined))
    mbr.me().then(setMember).catch(() => setMember(undefined))
  }, [session])

  const toggleLedger = async () => {
    if (ledger) return setLedger(undefined)
    try {
      setLedger(await mbr.myLedger())
    } catch (e) {
      toast(errorText(e))
    }
  }

  // 身份码：显示期间每 50 秒换一个新码（IAM-05 动态码）
  useEffect(() => {
    if (!showCode) return
    let alive = true
    const fetchCode = () =>
      call<IdentityCode>('/api/v1/iam/me/identity-code', { method: 'POST', idempotent: false })
        .then((c) => {
          if (alive) setCode(c)
        })
        .catch((e) => {
          if (alive) toast(errorText(e))
        })
    fetchCode()
    const timer = setInterval(fetchCode, REFRESH_MS)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [showCode])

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
    const ok = await confirm('注销账号', '注销后资料会被清除、无法恢复，账务记录按规定匿名保留。确定注销吗？')
    if (!ok) return
    try {
      await call('/api/v1/iam/me/deletion', { method: 'POST' })
      await logout()
      toast('账号已注销')
      nav.reLaunch(ROUTES.customer.C15Login)
    } catch (e) {
      if (e instanceof ApiError && e.code === 'IAM_DELETION_BLOCKED') {
        const reasons = (e.details.reasons as string[] | undefined) ?? []
        await confirm('暂时不能注销', reasons.join('\n') || e.message)
      } else toast(errorText(e))
    }
  }

  const doLogout = async () => {
    await logout()
    nav.reLaunch(ROUTES.customer.C15Login)
  }

  return (
    <View className='page'>
      <View className='card' onClick={() => nav.to(ROUTES.customer.C15Login)}>
        <View className='page__title'>
          <Text>{displayName(user)}</Text>
        </View>
        <View className='muted'>
          <Text>
            编号 {user.code} · 手机号 {user.phone_masked ?? '未授权'} · 点击编辑资料
          </Text>
        </View>
      </View>

      {member && (
        <View className='card'>
          <View className='row'>
            <Text className='card__title'>会员与储值</Text>
            <Text className='muted' onClick={() => nav.to(ROUTES.customer.C12Member)}>
              会员中心 ›
            </Text>
          </View>
          {member.memberships.length === 0 && <Text className='muted'>还没有会员卡</Text>}
          {member.memberships.map((m) => (
            <View key={m.id}>
              <View className='row'>
                <Text>{m.product_name}</Text>
                <Text className={m.state === 'VALID' ? '' : 'muted'}>
                  {membershipStateText(m.state)} · 至 {m.valid_to_day}
                </Text>
              </View>
              <Text className='muted'>
                {benefitText(m.benefit)}
                {m.benefit.daily_limit ? ` · 今天已用 ${m.used_today}` : ''}
              </Text>
            </View>
          ))}
          <View className='row' onClick={toggleLedger}>
            <Text>
              储值余额 {yuan(member.wallet.total_fen)}
              {member.wallet.bonus_fen > 0 ? `（含赠送 ${yuan(member.wallet.bonus_fen)}）` : ''}
            </Text>
            <Text className='muted'>{ledger ? '收起流水' : '流水 ›'}</Text>
          </View>
          {ledger?.length === 0 && <Text className='muted'>暂无流水</Text>}
          {ledger?.map((e) => (
            <View key={e.id} className='row'>
              <Text className='muted'>
                {dayText(e.created_at)} {clockText(e.created_at)} {ledgerTypeText(e.type, e.bucket)}
              </Text>
              <Text>{yuan(e.amount_fen)}</Text>
            </View>
          ))}
        </View>
      )}

      <View className='card' onClick={() => nav.to(ROUTES.customer.C14Data)}>
        <View className='row'>
          <Text className='card__title'>个人数据</Text>
          <Text className='muted'>游玩时长、玩过的桌游、月度报告 ›</Text>
        </View>
      </View>

      <View className='card' onClick={() => nav.to(ROUTES.customer.C18Matches)}>
        <View className='row'>
          <Text className='card__title'>我的对局</Text>
          <Text className='muted'>记胜负、常玩的桌游 ›</Text>
        </View>
      </View>

      <View className='card' onClick={() => nav.to(ROUTES.customer.C04Wishlist)}>
        <View className='row'>
          <Text className='card__title'>想玩清单</Text>
          <Text className='muted'>有货时提醒 ›</Text>
        </View>
      </View>

      <View className='card' onClick={() => nav.to(ROUTES.customer.C17Rentals)}>
        <View className='row'>
          <Text className='card__title'>我的租借</Text>
          <Text className='muted'>到期时间、押金 ›</Text>
        </View>
      </View>

      <View className='card' onClick={() => nav.to(ROUTES.customer.C16Coupons)}>
        <View className='row'>
          <Text className='card__title'>优惠券</Text>
          <Text className='muted'>结账时自动使用 ›</Text>
        </View>
      </View>

      <View className='card' onClick={() => nav.to(ROUTES.customer.C13Bills)}>
        <View className='row'>
          <Text className='card__title'>我的账单</Text>
          <Text className='muted'>付款记录、退款 ›</Text>
        </View>
      </View>

      {debts && debts.orders.length > 0 && (
        <View className='card'>
          <View className='card__title error'>
            <Text>未补缴的欠款 {yuan(debts.total_due_fen)}</Text>
          </View>
          <View className='muted'>
            <Text>补缴前不能入桌、预约或参加组局。</Text>
          </View>
          {debts.orders.map((o) => (
            <View key={o.id} className='row' onClick={() => nav.to(`${ROUTES.customer.C07Pay}?code=${o.pay_code}`)}>
              <Text>
                {o.business_day} · {o.code}
              </Text>
              <Text className='error'>{yuan(o.total_fen - o.paid_fen)} 去补缴 ›</Text>
            </View>
          ))}
        </View>
      )}

      <View className='card center'>
        <View className='row'>
          <Text>我的身份码</Text>
          <Switch checked={showCode} onChange={(e) => setShowCode(e.detail.value)} />
        </View>
        {showCode && code && (
          <View>
            <QrCode text={code.text} />
            <View className='muted'>
              <Text>出示给店员扫描。每分钟自动刷新，截图很快失效。</Text>
            </View>
          </View>
        )}
      </View>

      <View className='card'>
        <View className='card__title'>
          <Text>隐私</Text>
        </View>
        <View className='row'>
          <Text>允许出现在别人的同伴列表中</Text>
          <Switch checked={user.show_in_companions} onChange={(e) => togglePrivacy(e.detail.value)} />
        </View>
      </View>

      <View className='actions'>
        <Button onClick={() => scanAndOpen(!!session.staff)}>扫一扫</Button>
        {session.staff && (
          <Button
            onClick={() => {
              setMode('staff')
              nav.reLaunch(homeOf('staff'))
            }}
          >
            切换到店员模式
          </Button>
        )}
        <Button onClick={doLogout}>退出登录</Button>
        <Button size='mini' type='warn' onClick={deleteAccount}>
          注销账号
        </Button>
      </View>
      <HealthBadge />
      <TabBar tabs={CUSTOMER_TABS} current={ROUTES.customer.C11Me} />
    </View>
  )
}
