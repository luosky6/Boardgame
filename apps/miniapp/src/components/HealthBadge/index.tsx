import { Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { fetchHealth } from '@/services/health'

export default function HealthBadge() {
  const [status, setStatus] = useState('检查中…')
  useEffect(() => {
    fetchHealth().then(setStatus)
  }, [])
  return (
    <View className='page__hint'>
      <Text>后端状态：{status}</Text>
    </View>
  )
}
