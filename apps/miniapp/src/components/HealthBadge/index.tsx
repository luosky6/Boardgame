import { Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { useT } from '@/i18n'
import { fetchHealth } from '@/services/health'

export default function HealthBadge() {
  const { t } = useT()
  const [status, setStatus] = useState<string>()
  useEffect(() => {
    fetchHealth().then(setStatus)
  }, [])
  return (
    <View className='page__hint'>
      <Text>{t('后端状态：{{status}}', { status: status ?? t('检查中…') })}</Text>
    </View>
  )
}
