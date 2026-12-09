import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import BadgeMedal from '@/components/BadgeMedal'
import { errorText } from '@/services/api'
import { mbr, type Badge } from '@/services/mbr'
import { dayText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const UNIT: Record<string, string> = { TITLES_PLAYED: '款', VISITS: '天', MECHANIC: '款', RATINGS: '次' }

/** 达成条件，由类型、门槛、机制生成（店长写的说明另外显示） */
export function badgeCondition(b: Pick<Badge, 'kind' | 'threshold' | 'mechanic'>): string {
  if (b.kind === 'VISITS') return `到店 ${b.threshold} 天`
  if (b.kind === 'TITLES_PLAYED') return `玩过 ${b.threshold} 款桌游`
  if (b.kind === 'MECHANIC') return `玩过 ${b.threshold} 款「${b.mechanic ?? '指定机制'}」桌游`
  return `给 ${b.threshold} 款桌游打分`
}

/** C-22 我的徽章（S18，MBR-12）：总览、已获得、未获得（按完成度排序，显示进度）。只有本人能看；获得后永久保留。 */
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
  if (list.length === 0) return <View className='page card muted'>门店还没有设置徽章</View>
  const got = list.filter((b) => b.awarded_at).sort((a, b) => (b.awarded_at ?? '').localeCompare(a.awarded_at ?? ''))
  const todo = list.filter((b) => !b.awarded_at).sort((a, b) => b.progress / b.threshold - a.progress / a.threshold)
  const next = todo[0]

  // 条件一行（系统生成），店长写的说明另起一行
  const desc = (b: Badge) => (
    <>
      <Text className='c22__cond'>{badgeCondition(b)}</Text>
      {b.description && b.description !== badgeCondition(b) && <Text className='muted c22__desc'>{b.description}</Text>}
    </>
  )

  return (
    <View className='page c22'>
      <View className='card c22__sum'>
        <View className='c22__sum-body'>
          <Text className='muted'>已获得徽章</Text>
          <Text className='c22__sum-value'>
            {got.length}
            <Text className='c22__sum-total'> / {list.length}</Text>
          </Text>
          <Text className='muted'>{next ? `离「${next.name}」还差 ${next.threshold - next.progress} ${UNIT[next.kind] ?? ''}` : '全部集齐了'}</Text>
        </View>
        {got[0] && <BadgeMedal icon={got[0].icon} kind={got[0].kind} earned size={112} />}
      </View>

      {got.length > 0 && (
        <>
          <View className='sec'>
            <Text className='sec__title'>已获得（{got.length}）</Text>
          </View>
          <View className='c22__grid'>
            {got.map((b) => (
              <View key={b.code} className='card c22__badge c22__badge--on'>
                <BadgeMedal icon={b.icon} kind={b.kind} earned />
                <Text className='c22__name'>{b.name}</Text>
                {desc(b)}
                <Text className='tag tag--success'>{b.awarded_at ? `${dayText(b.awarded_at)} 获得` : '已获得'}</Text>
              </View>
            ))}
          </View>
        </>
      )}
      {todo.length > 0 && (
        <>
          <View className='sec'>
            <Text className='sec__title'>未获得（{todo.length}）</Text>
          </View>
          <View className='c22__grid'>
            {todo.map((b) => (
              <View key={b.code} className='card c22__badge'>
                <BadgeMedal icon={b.icon} kind={b.kind} earned={false} />
                <Text className='c22__name'>{b.name}</Text>
                {desc(b)}
                <View className='c22__bar'>
                  <View className='c22__bar-fill' style={{ width: `${Math.min(100, Math.round((b.progress / b.threshold) * 100))}%` }} />
                </View>
                <Text className='muted c22__num'>
                  {b.progress} / {b.threshold} {UNIT[b.kind] ?? ''}
                </Text>
              </View>
            ))}
          </View>
        </>
      )}
      <View className='note'>徽章按你的到店、游玩和评分记录自动发放，获得后永久保留，只有你自己能看到。</View>
    </View>
  )
}
