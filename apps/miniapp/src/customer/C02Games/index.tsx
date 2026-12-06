import { Button, Image, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useEffect, useState } from 'react'
import { nav, toast, track } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import TabBar from '@/components/TabBar'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { call, errorText } from '@/services/api'
import { players, query, stars, type Term, type TitleBrief } from '@/services/games'
import { usePageView } from '@/hooks/usePageView'

const PLAYERS = [2, 3, 4, 5, 6, 8]
const DIFFICULTY = [1, 2, 3, 4]
const DURATION = [30, 60, 90, 120]

/** 单选筛选条：再点一次取消 */
function Chips<T extends number>(props: { label: string; values: T[]; value?: T; text: (v: T) => string; onChange: (v?: T) => void }) {
  return (
    <View className='chips'>
      <Text className='muted'>{props.label}</Text>
      {props.values.map((v) => (
        <Text key={v} className={`chip ${props.value === v ? 'chip--on' : ''}`} onClick={() => props.onChange(props.value === v ? undefined : v)}>
          {props.text(v)}
        </Text>
      ))}
    </View>
  )
}

/**
 * C-02 桌游库（S3 基础版）：搜索（名称、别名、编号）；筛选人数、难度上限、时长上限、机制（多选需全部满足）；
 * 每款显示"几盒可用"（只算在架）。不需要登录。想玩清单在 S6。
 */
export default function C02Games() {
  usePageView('C-02')
  const [q, setQ] = useState('')
  const [playerCount, setPlayers] = useState<number>()
  const [maxDifficulty, setDifficulty] = useState<number>()
  const [maxDuration, setDuration] = useState<number>()
  const [mechanics, setMechanics] = useState<string[]>([])
  const [terms, setTerms] = useState<Term[]>([])
  const [items, setItems] = useState<TitleBrief[]>()
  const [showFilters, setShowFilters] = useState(false)

  const load = useCallback(async () => {
    try {
      const path =
        '/api/v1/gam/titles' +
        query({ q: q.trim() || undefined, players: playerCount, max_difficulty: maxDifficulty, max_duration: maxDuration, mechanic: mechanics })
      const found = await call<TitleBrief[]>(path)
      setItems(found)
      // 只记筛选条件和结果数，不记搜索原文（tracking.md §3）
      track.track('game_search', {
        has_query: !!q.trim(),
        players: playerCount ?? null,
        max_difficulty: maxDifficulty ?? null,
        max_duration: maxDuration ?? null,
        mechanics: mechanics.length,
        results: found.length
      })
    } catch (e) {
      toast(errorText(e))
    }
  }, [q, playerCount, maxDifficulty, maxDuration, mechanics])

  useDidShow(() => {
    call<Term[]>('/api/v1/gam/vocabulary?kind=MECHANIC')
      .then((ts) => setTerms(ts.filter((t) => t.active)))
      .catch(() => undefined)
  })
  // 筛选变化立即查询；搜索框在确认时查询
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => void load(), [playerCount, maxDifficulty, maxDuration, mechanics])

  const toggleMechanic = (id: string) => setMechanics((m) => (m.includes(id) ? m.filter((x) => x !== id) : [...m, id]))
  const filterCount = [playerCount, maxDifficulty, maxDuration].filter(Boolean).length + mechanics.length

  return (
    <View className='page'>
      <Text className='page__title'>桌游库</Text>
      <View className='row'>
        <Input className='field' style={{ flex: 1 }} placeholder='搜索名称或编号' confirmType='search' value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={load} />
        <Button size='mini' onClick={load}>
          搜索
        </Button>
      </View>
      <View className='row'>
        <Text className='muted' onClick={() => setShowFilters(!showFilters)}>
          筛选{filterCount ? `（${filterCount}）` : ''} {showFilters ? '▲' : '▼'}
        </Text>
        {filterCount > 0 && (
          <Text
            className='muted'
            onClick={() => {
              setPlayers(undefined)
              setDifficulty(undefined)
              setDuration(undefined)
              setMechanics([])
            }}
          >
            清除筛选
          </Text>
        )}
      </View>
      {showFilters && (
        <View className='card'>
          <Chips label='人数' values={PLAYERS} value={playerCount} text={(v) => `${v}人`} onChange={setPlayers} />
          <Chips label='难度≤' values={DIFFICULTY} value={maxDifficulty} text={(v) => `${v}`} onChange={setDifficulty} />
          <Chips label='时长≤' values={DURATION} value={maxDuration} text={(v) => `${v}分`} onChange={setDuration} />
          <View className='chips'>
            <Text className='muted'>机制</Text>
            {terms.map((t) => (
              <Text key={t.id} className={`chip ${mechanics.includes(t.id) ? 'chip--on' : ''}`} onClick={() => toggleMechanic(t.id)}>
                {t.name}
              </Text>
            ))}
          </View>
        </View>
      )}
      {items?.length === 0 && (
        <View className='card center muted'>
          <Text>没有符合条件的桌游</Text>
        </View>
      )}
      {items?.map((t) => (
        <View key={t.id} className='card game-item' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${t.id}`)}>
          {t.cover_url && <Image className='game-thumb' src={t.cover_url} mode='aspectFill' lazyLoad />}
          <View className='game-item__body'>
            <View className='row'>
              <Text className='card__title'>
                {t.name}
                {t.kind === 'EXPANSION' ? '（扩展）' : ''}
              </Text>
              <Text className={t.available_count > 0 ? '' : 'muted'}>{t.available_count > 0 ? `${t.available_count} 盒可用` : '暂无可用'}</Text>
            </View>
            <View className='muted'>
              <Text>
                {players(t)} · {t.duration_min} 分钟 · {stars(t.difficulty)}
                {t.mechanics.length ? ` · ${t.mechanics.join('、')}` : ''}
              </Text>
            </View>
          </View>
        </View>
      ))}
      <TabBar tabs={CUSTOMER_TABS} current={ROUTES.customer.C02Games} />
    </View>
  )
}
