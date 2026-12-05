import type { components } from '@boardgame/api-client'
import { Button, Switch, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import HealthBadge from '@/components/HealthBadge'
import QrCode from '@/components/QrCode'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import { homeOf, setMode } from '@/services/mode'
import { scanAndOpen } from '@/services/scanOpen'
import { displayName, logout, setCachedUser, type MeOut } from '@/services/session'

type IdentityCode = components['schemas']['IdentityCodeOut']

const REFRESH_MS = 50_000 // 码 60 秒有效，提前刷新

/** C-11 我的（S2 部分）：资料、身份码、隐私设置、注销、退出登录。会员、储值、账单等在后续切片加入。 */
export default function C11Me() {
  const { session, setSession } = useSession()
  const [code, setCode] = useState<IdentityCode | null>(null)
  const [showCode, setShowCode] = useState(false)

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
