import { Button, Input, Text, View } from '@tarojs/components'
import LangSwitch from '@/components/LangSwitch'
import { useRouter } from '@tarojs/taro'
import { useState } from 'react'
import { auth, nav, toast } from '@/adapters'
import { useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { call, errorText } from '@/services/api'
import { homeOf, modeFor } from '@/services/mode'
import { login, setCachedUser, type MeOut } from '@/services/session'
import { usePageView } from '@/hooks/usePageView'

/**
 * C-15 登录与资料（IAM-01、IAM-02）。
 * 未登录：微信登录（MVP 为模拟登录，选择演示身份），首次登录自动建号。
 * 已登录：填写昵称和头像（可以不填），可选授权手机号。
 * 参数 next：登录后要回到的页面（扫码直达需要登录的确认页时使用）。
 */
export default function C15Login() {
  usePageView('C-15')
  const { t } = useT()
  const { params } = useRouter()
  const { session, setSession } = useSession({ required: false })
  const [busy, setBusy] = useState(false)
  const [nickname, setNickname] = useState<string>()
  const [avatar, setAvatar] = useState<string>()

  const doLogin = async () => {
    setBusy(true)
    try {
      const out = await login()
      if (params.next) nav.reLaunch(decodeURIComponent(params.next))
      else if (!out.user.nickname) setSession({ user: out.user, staff: out.staff ?? null })
      else nav.reLaunch(homeOf(modeFor(out.staff)))
    } catch (e) {
      // 取消选择身份也会走到这里
      if (e instanceof Error && /cancel/i.test(e.message)) return
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  if (session === undefined) return <View className='page' />

  if (!session) {
    return (
      <View className='page center'>
        <View className='page__title'>
          <Text>{t('欢迎来到桌游店')}</Text>
        </View>
        <View className='page__hint'>
          <Text>{t('首次登录会自动创建账户，不需要手机号。')}</Text>
        </View>
        <View className='actions'>
          <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={doLogin}>
            {t('微信登录')}
          </Button>
        </View>
        <LangSwitch />
      </View>
    )
  }

  const user = session.user
  const update = (u: MeOut) => {
    setCachedUser(u)
    setSession({ ...session, user: u })
  }
  const save = async () => {
    setBusy(true)
    try {
      const u = await call<MeOut>('/api/v1/iam/me', {
        method: 'PATCH',
        body: {
          nickname: (nickname ?? user.nickname ?? '').trim() || null,
          avatar_url: (avatar ?? user.avatar_url ?? '').trim() || null,
          show_in_companions: user.show_in_companions,
          version: user.version
        }
      })
      update(u)
      toast(t('已保存'))
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const bindPhone = async () => {
    const code = await auth.getPhoneCode()
    if (!code) return
    try {
      update(await call<MeOut>('/api/v1/iam/me/phone', { method: 'POST', body: { code } }))
      toast(t('手机号已授权'))
    } catch (e) {
      toast(errorText(e))
    }
  }

  return (
    <View className='page'>
      <View className='card'>
        <View className='card__title'>
          <Text>{t('我的资料')}</Text>
        </View>
        <View className='muted'>
          <Text>{t('用户编号 {{code}}（昵称不填时，店员看到的是编号）', { code: user.code })}</Text>
        </View>
        <Input
          className='field'
          placeholder={t('昵称（可不填）')}
          maxlength={20}
          value={nickname ?? user.nickname ?? ''}
          onInput={(e) => setNickname(e.detail.value)}
        />
        <Input
          className='field'
          placeholder={t('头像链接（可不填）')}
          value={avatar ?? user.avatar_url ?? ''}
          onInput={(e) => setAvatar(e.detail.value)}
        />
        <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={save}>
          {t('保存')}
        </Button>
      </View>
      <View className='card'>
        <View className='row'>
          <Text>{t('手机号')}</Text>
          <Text className='muted'>{user.phone_masked ?? t('未授权')}</Text>
        </View>
        <View className='muted'>
          <Text>{t('可选。只加密保存，店员只能看到脱敏号码，不影响任何功能。')}</Text>
        </View>
        <Button size='mini' onClick={bindPhone}>
          {user.phone_masked ? t('更换手机号') : t('授权手机号')}
        </Button>
      </View>
      <View className='actions'>
        <Button onClick={() => nav.reLaunch(homeOf(modeFor(session.staff)))}>{t('完成')}</Button>
        <Button size='mini' onClick={() => nav.backOr(ROUTES.customer.C11Me)}>
          {t('返回')}
        </Button>
      </View>
    </View>
  )
}
