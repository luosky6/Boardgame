import { Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { homeOf, modeFor } from '@/services/mode'
import { loadSession } from '@/services/session'

/** 启动页（IA §1）：未登录 → C-15；有店员身份 → 上次的模式（默认店员工作台）；否则顾客首页。 */
export default function Entry() {
  const [error, setError] = useState('')
  useEffect(() => {
    loadSession(true)
      .then((s) => nav.reLaunch(s ? homeOf(modeFor(!!s.staff)) : ROUTES.customer.C15Login))
      .catch((e) => setError(errorText(e)))
  }, [])
  return (
    <View className='page'>
      {error && <Text className='page__hint'>{error}</Text>}
    </View>
  )
}
