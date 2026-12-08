import { Image, Input, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useState } from 'react'
import { nav, scan, toast, track } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import Icon from '@/components/Icon'
import { ROUTES } from '@/routes'
import { call, errorText } from '@/services/api'
import { players, query, stars, type Term, type TitleBrief } from '@/services/games'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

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
 * 全部桌游（S16，原 C-02 完整列表）：搜索（名称、别名、编号）；筛选人数、难度上限、时长上限、机制（多选需全部满足）；
 * 每款显示"几盒可用"（只算在架）。不需要登录；不含即将到店的作品（后端过滤）。
 * 从 C-02 首页进入时可带参数 q（搜索词）、players（人数）、filters=1（展开筛选）。
 */
export default function C19AllGames() {
  usePageView('C-19')
  const { params } = useRouter()
  const [q, setQ] = useState(params.q ? decodeURIComponent(params.q) : '')
  const [playerCount, setPlayers] = useState<number | undefined>(params.players ? Number(params.players) : undefined)
  const [maxDifficulty, setDifficulty] = useState<number>()
  const [maxDuration, setDuration] = useState<number>()
  const [mechanics, setMechanics] = useState<string[]>([])
  const [terms, setTerms] = useState<Term[]>([])
  const [items, setItems] = useState<TitleBrief[]>()
  const [showFilters, setShowFilters] = useState(params.filters === '1')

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

  const scanBox = async () => {
    const res = await scan.scan().catch(() => null)
    if (!res?.value) return
    // 只打开页面（硬性规则 7）：盒子码是 /g/<令牌> 链接，取最后一段交给 C-03
    const tag = res.value.split('/g/').pop()?.split(/[?#]/)[0]
    if (tag) nav.to(`${ROUTES.customer.C03Game}?tag=${encodeURIComponent(tag)}&via=scan`)
  }
  const shelf = items?.reduce((n, t) => n + t.available_count, 0) ?? 0

  return (
    <View className='page c02 c19'>
      <View className='c02__search'>
        <Icon name='search' size={36} />
        <Input className='c02__input' placeholder='搜索名称' confirmType='search' value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={load} />
        <View className='c02__scan' onClick={scanBox}>
          <Icon name='scan' size={40} />
        </View>
      </View>
      <View className='chips chips--scroll'>
        <Text className={`chip ${filterCount ? 'chip--on' : ''}`} onClick={() => setShowFilters(!showFilters)}>
          筛选{filterCount ? `（${filterCount}）` : ''} {showFilters ? '▲' : '▼'}
        </Text>
        {PLAYERS.slice(0, 4).map((v) => (
          <Text key={v} className={`chip ${playerCount === v ? 'chip--on' : ''}`} onClick={() => setPlayers(playerCount === v ? undefined : v)}>
            {v} 人局
          </Text>
        ))}
        {filterCount > 0 && (
          <Text
            className='chip'
            onClick={() => {
              setPlayers(undefined)
              setDifficulty(undefined)
              setDuration(undefined)
              setMechanics([])
            }}
          >
            清除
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
      {items && (
        <View className='muted c02__total'>
          共 {items.length} 款 · 在架 {shelf} 盒
        </View>
      )}
      {items?.length === 0 && (
        <View className='card center muted'>
          <Text>没有符合条件的桌游</Text>
        </View>
      )}
      <View className='c02__grid'>
        {items?.map((t) => (
          <View key={t.id} className='game-item' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${t.id}`)}>
            {t.cover_url ? (
              <Image className='game-item__cover' src={t.cover_url} mode='aspectFill' lazyLoad />
            ) : (
              <View className='game-item__cover game-item__cover--empty'>{t.name.slice(0, 1)}</View>
            )}
            <Text className={`game-item__avail ${t.available_count > 0 ? '' : 'game-item__avail--none'}`}>
              {t.available_count > 0 ? `${t.available_count} 盒可用` : '暂无可用'}
            </Text>
            <View className='game-item__body'>
              <Text className='game-item__name'>
                {t.name}
                {t.kind === 'EXPANSION' ? '（扩展）' : ''}
              </Text>
              <Text className='muted'>
                {players(t)} · {t.duration_min} 分钟 · {stars(t.difficulty)}
              </Text>
            </View>
          </View>
        ))}
      </View>
    </View>
  )
}
