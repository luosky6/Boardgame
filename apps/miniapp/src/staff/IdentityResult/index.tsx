import type { components } from '@boardgame/api-client'
import { Button, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { call, errorText } from '@/services/api'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'

type UserBrief = components['schemas']['UserBrief']

/** 扫顾客身份码的识别结果（IAM-05）：只识别，不触发任何操作。手机号只显示脱敏结果。 */
export default function IdentityResult() {
  usePageView('Identity')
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
    <View className='page'>
      <MessageBell />
      <View className='card bell-clear'>
        {error && <Text className='error'>{error}</Text>}
        {user && (
          <View>
            <View className='page__title'>
              <Text>{user.nickname || user.code}</Text>
            </View>
            <View className='row'>
              <Text>用户编号</Text>
              <Text>{user.code}</Text>
            </View>
            <View className='row'>
              <Text>手机号</Text>
              <Text>{user.phone_masked ?? '未授权'}</Text>
            </View>
          </View>
        )}
      </View>
      <Button onClick={() => nav.backOr(ROUTES.staff.S01Tables)}>返回</Button>
    </View>
  )
}
