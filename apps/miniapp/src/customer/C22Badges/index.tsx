import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { TIER_NAMES } from '@boardgame/badge-art'
import BadgeMedal from '@/components/BadgeMedal'
import Sheet from '@/components/Sheet'
import { errorText } from '@/services/api'
import { mbr, type Badge } from '@/services/mbr'
import { dayText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const UNIT: Record<string, string> = { TITLES_PLAYED: '款', VISITS: '天', MECHANIC: '款', RATINGS: '次' }

/** 达成条件，由类型、门槛、机制生成（店长写的说明另外显示）；不传门槛时用下一级门槛 */
export function badgeCondition(b: Pick<Badge, 'kind' | 'threshold' | 'mechanic'>, n = b.threshold): string {
  if (b.kind === 'VISITS') return `到店 ${n} 天`
  if (b.kind === 'TITLES_PLAYED') return `玩过 ${n} 款桌游`
  if (b.kind === 'MECHANIC') return `玩过 ${n} 款「${b.mechanic ?? '指定机制'}」桌游`
  return `给 ${n} 款桌游打分`
}

const levels = (b: Badge) => b.thresholds.length
const maxed = (b: Badge) => b.tier >= levels(b)
const ratio = (b: Badge) => Math.min(1, b.progress / b.threshold)
/** 级别名：分级徽章是 铜 / 银 / 金，单级徽章不显示级别 */
const tierName = (b: Badge, t = b.tier) => (levels(b) > 1 ? TIER_NAMES[t] ?? '' : '')

function Bar({ b }: { b: Badge }) {
  return (
    <>
      <View className='c22__bar'>
        <View className='c22__bar-fill' style={{ width: `${Math.round(ratio(b) * 100)}%` }} />
      </View>
      <Text className='muted c22__num'>
        {b.progress} / {b.threshold} {UNIT[b.kind] ?? ''}
      </Text>
    </>
  )
}

/**
 * C-22 我的徽章（S18，MBR-12）：总览、已获得、未获得（按完成度排序，显示进度）。
 * 徽章最多分三级（铜、银、金）；列表里奖章平涂，点开看大图（光泽）和各级条件。只有本人能看；获得后永久保留。
 */
export default function C22Badges() {
  usePageView('C-22')
  const [list, setList] = useState<Badge[]>()
  const [error, setError] = useState('')
  const [open, setOpen] = useState<Badge>()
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
  const got = list.filter((b) => b.tier > 0).sort((a, b) => (b.tier_awarded_at ?? '').localeCompare(a.tier_awarded_at ?? ''))
  const todo = list.filter((b) => b.tier === 0).sort((a, b) => ratio(b) - ratio(a))
  const next = [...todo, ...got.filter((b) => !maxed(b))].sort((a, b) => ratio(b) - ratio(a))[0]
  const nextText = next
    ? `离${next.tier > 0 ? `「${next.name}」${tierName(next, next.tier + 1)}级` : `「${next.name}」`}还差 ${next.threshold - next.progress} ${UNIT[next.kind] ?? ''}`
    : '全部集齐了'

  const medal = (b: Badge, size?: number, sheen?: boolean) => (
    <BadgeMedal icon={b.icon} kind={b.kind} tier={b.tier} levels={levels(b)} size={size} sheen={sheen} />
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
          <Text className='muted'>{nextText}</Text>
        </View>
        {got[0] && medal(got[0], 128)}
      </View>

      {got.length > 0 && (
        <>
          <View className='sec'>
            <Text className='sec__title'>已获得（{got.length}）</Text>
          </View>
          <View className='c22__grid'>
            {got.map((b) => (
              <View key={b.code} className='card c22__badge' onClick={() => setOpen(b)}>
                {medal(b)}
                <Text className='c22__name'>{b.name}</Text>
                <Text className='tag tag--success'>
                  {tierName(b) ? `${tierName(b)}级 · ` : ''}
                  {b.tier_awarded_at ? `${dayText(b.tier_awarded_at)} 获得` : '已获得'}
                </Text>
                {maxed(b) ? (
                  <Text className='muted c22__desc'>{levels(b) > 1 ? '已到最高级' : badgeCondition(b)}</Text>
                ) : (
                  <>
                    <Text className='c22__cond'>
                      {tierName(b, b.tier + 1)}级：{badgeCondition(b)}
                    </Text>
                    <Bar b={b} />
                  </>
                )}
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
              <View key={b.code} className='card c22__badge' onClick={() => setOpen(b)}>
                {medal(b)}
                <Text className='c22__name'>{b.name}</Text>
                <Text className='c22__cond'>{badgeCondition(b)}</Text>
                <Bar b={b} />
              </View>
            ))}
          </View>
        </>
      )}
      <View className='note'>徽章按你的到店、游玩和评分记录自动发放，可以升级（铜、银、金），获得后永久保留，只有你自己能看到。点徽章看详情。</View>

      <Sheet dim open={!!open} onClose={() => setOpen(undefined)}>
        {open && (
          <View className='c22__detail'>
            {medal(open, 280, true)}
            <Text className='c22__detail-name'>{open.name}</Text>
            {open.description && <Text className='muted'>{open.description}</Text>}
            {open.tier > 0 && (
              <Text className='tag tag--success'>
                {tierName(open) ? `${tierName(open)}级 · ` : ''}
                {open.tier_awarded_at ? `${dayText(open.tier_awarded_at)} 获得` : '已获得'}
              </Text>
            )}
            <View className='c22__levels'>
              {open.thresholds.map((t, i) => {
                const lv = i + 1
                const done = open.tier >= lv
                return (
                  <View key={t} className={`c22__level${done ? ' c22__level--done' : ''}`}>
                    <BadgeMedal icon={open.icon} kind={open.kind} tier={done ? lv : 0} levels={levels(open)} size={72} />
                    <View className='c22__level-body'>
                      <Text className='c22__level-name'>{levels(open) > 1 ? `${TIER_NAMES[lv]}级` : '达成条件'}</Text>
                      <Text className='muted'>{badgeCondition(open, t)}</Text>
                    </View>
                    <Text className={done ? 'tag tag--success' : 'muted c22__num'}>
                      {done ? '已达成' : `${Math.min(open.progress, t)} / ${t}`}
                    </Text>
                  </View>
                )
              })}
            </View>
          </View>
        )}
      </Sheet>
    </View>
  )
}
