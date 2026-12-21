import { Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { homeOf, modeFor } from '@/services/mode'
import { rememberChannel, rememberReferrer } from '@/services/channel'
import { loadSession } from '@/services/session'

/**
 * 启动页（IA §1）：未登录 → 顾客首页，不用登录就能看（S26）；有店员身份 → 上次的模式（默认店员工作台）；否则顾客首页。
 * 带 ch=<渠道编号> 时先记下获客渠道（S13a，DAT-03）；带 ref=<用户编号> 时记下邀请人（S18）。
 */
export default function Entry() {
  const [error, setError] = useState('')
  const { ch, ref } = useRouter().params
  useEffect(() => {
    rememberChannel(ch)
    rememberReferrer(ref)
    loadSession(true)
      .then((s) => nav.reLaunch(s ? homeOf(modeFor(s.staff)) : ROUTES.customer.C01Home))
      .catch((e) => setError(errorText(e)))
  }, [ch, ref])
  return (
    <View className='page'>
      {error && <Text className='page__hint'>{error}</Text>}
    </View>
  )
}
