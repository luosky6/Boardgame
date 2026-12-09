import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import Icon from '@/components/Icon'
import { errorText } from '@/services/api'
import { mbr, type Badge } from '@/services/mbr'
import { dayText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const UNIT: Record<string, string> = { TITLES_PLAYED: '款', VISITS: '天', MECHANIC: '款', RATINGS: '次' }

/** C-22 我的徽章（S18，MBR-12）：已获得的和还差多少的。只有本人能看；获得后永久保留。 */
export default function C22Badges() {
  usePageView('C-22')
  const [list, setList] = useState<Badge[]>()
  const [error, setError] = useState('')
  useDidShow(() => {
    mbr
      .badges()
      .then((b) => {
        setList(b)
        setError('')
      })
      .catch((e) => setError(errorText(e)))
  })
  if (error) return <View className='page card center error'>{error}</View>
  if (!list) return <View className='page muted'>加载中…</View>
  const got = list.filter((b) => b.awarded_at)
  const todo = list.filter((b) => !b.awarded_at)
  return (
    <View className='page c22'>
      {list.length === 0 && <View className='card muted'>门店还没有设置徽章</View>}
      {got.length > 0 && (
        <>
          <View className='sec'>
            <Text className='sec__title'>已获得（{got.length}）</Text>
          </View>
          <View className='c22__grid'>
            {got.map((b) => (
              <View key={b.code} className='card c22__badge'>
                <View className='c22__icon c22__icon--on'>
                  <Icon name='star' size={44} />
                </View>
                <Text className='c22__name'>{b.name}</Text>
                <Text className='muted c22__desc'>{b.description}</Text>
                <Text className='muted'>{b.awarded_at ? `${dayText(b.awarded_at)} 获得` : ''}</Text>
              </View>
            ))}
          </View>
        </>
      )}
      {todo.length > 0 && (
        <>
          <View className='sec'>
            <Text className='sec__title'>未获得</Text>
          </View>
          <View className='c22__grid'>
            {todo.map((b) => (
              <View key={b.code} className='card c22__badge'>
                <View className='c22__icon'>
                  <Icon name='star' size={44} />
                </View>
                <Text className='c22__name'>{b.name}</Text>
                <Text className='muted c22__desc'>{b.description}</Text>
                <View className='c22__bar'>
                  <View className='c22__bar-fill' style={{ width: `${Math.min(100, Math.round((b.progress / b.threshold) * 100))}%` }} />
                </View>
                <Text className='muted'>
                  {b.progress} / {b.threshold} {UNIT[b.kind] ?? ''}
                </Text>
              </View>
            ))}
          </View>
        </>
      )}
      <Text className='muted'>徽章由系统按你的到店、游玩和评分记录自动发放，获得后永久保留。</Text>
    </View>
  )
}
