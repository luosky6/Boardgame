import type { components } from '@boardgame/api-client'
import { Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import { useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { call, errorText } from '@/services/api'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

type UserBrief = components['schemas']['UserBrief']

/** 扫顾客身份码的识别结果（IAM-05）：只识别，不触发任何操作。手机号只显示脱敏结果。 */
export default function IdentityResult() {
  usePageView('Identity')
  const { t } = useT()
  const { params } = useRouter()
  const text = params.text ? decodeURIComponent(params.text) : ''
  const { session } = useSession({ staff: true })
  const [user, setUser] = useState<UserBrief>()
  const [error, setError] = useState('')

  useEffect(() => {
    if (!session) return
    call<UserBrief>('/api/v1/iam/identity-codes/resolve', { method: 'POST', body: { text }, idempotent: false })
      .then(setUser)
      .catch((e) => setError(errorText(e)))
  }, [session, text])

  return (
    <View className='page page--with-bar idr'>
      {error && <View className='card error'>{error}</View>}
      {user && (
        <>
          {/* 定稿「扫码结果」：头像圆 + 名字，下面一张信息卡 */}
          <View className='id-hero'>
            <Text className='id-hero__avatar'>{(user.nickname || user.code).slice(0, 1)}</Text>
            <Text className='id-hero__name'>{user.nickname || user.code}</Text>
          </View>
          <View className='list'>
            <View className='kv'>
              <Text className='kv__k'>{t('用户编号')}</Text>
              <Text>{user.code}</Text>
            </View>
            <View className='kv'>
              <Text className='kv__k'>{t('手机号')}</Text>
              <Text>{user.phone_masked ?? t('未授权')}</Text>
            </View>
          </View>
        </>
      )}
      <View className='note note--brand'>{t('扫码只识别身份，不触发任何操作。需要入桌绑定、扣储值或租出时，到对应页面再扫。')}</View>
      <View className='bottom-bar'>
        <Text className='btn btn--ghost' style={{ flex: 1 }} onClick={() => nav.backOr(ROUTES.staff.S01Tables)}>
          {t('返回')}
        </Text>
      </View>
    </View>
  )
}
