import { Image, Input, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useState } from 'react'
import { nav, toast, track } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import Icon from '@/components/Icon'
import { ROUTES } from '@/routes'
import { useT } from '@/i18n'
import { call, errorText } from '@/services/api'
import { players, query, stars, type Term, type TitleBrief } from '@/services/games'
import { rules, type RuleGame } from '@/services/rules'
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
 * 从桌游助手来选桌游时带 ask=1：不列扩展，能问规则的排前面，没有规则资料的标灰（仍能看详情）。
 * 从 C-02 首页进入时可带参数 q（搜索词）、players（人数）、filters=1（展开筛选）。
 */
export default function C19AllGames() {
  usePageView('C-19')
  const { t } = useT()
  const { params } = useRouter()
  const [q, setQ] = useState(params.q ? decodeURIComponent(params.q) : '')
  const [playerCount, setPlayers] = useState<number | undefined>(params.players ? Number(params.players) : undefined)
  const [maxDifficulty, setDifficulty] = useState<number>()
  const [maxDuration, setDuration] = useState<number>()
  const [mechanics, setMechanics] = useState<string[]>([])
  const [terms, setTerms] = useState<Term[]>([])
  const [items, setItems] = useState<TitleBrief[]>()
  const asking = params.ask === '1'
  /** 能问规则的桌游（按作品）；空 = 不用标 */
  const [known, setKnown] = useState<Map<string, RuleGame>>()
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
    if (asking)
      rules
        .games()
        .then((r) => setKnown(r.enabled ? new Map(r.games.map((g) => [g.title_id, g])) : undefined))
        .catch(() => undefined)
    call<Term[]>('/api/v1/gam/vocabulary?kind=MECHANIC')
      .then((ts) => setTerms(ts.filter((x) => x.active)))
      .catch(() => undefined)
  })
  // 筛选变化立即查询；搜索框在确认时查询
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => void load(), [playerCount, maxDifficulty, maxDuration, mechanics])

  const toggleMechanic = (id: string) => setMechanics((m) => (m.includes(id) ? m.filter((x) => x !== id) : [...m, id]))
  const filterCount = [playerCount, maxDifficulty, maxDuration].filter(Boolean).length + mechanics.length

  // 本桌的 → 能问规则的 → 其余，各组内保持原来的顺序
  const rank = (x: TitleBrief) => (known?.get(x.id)?.at_table ? 0 : known?.has(x.id) ? 1 : 2)
  const list = asking ? items?.filter((x) => x.kind !== 'EXPANSION').sort((a, b) => rank(a) - rank(b)) : items
  const badge = (x: TitleBrief) => {
    if (known) return known.get(x.id)?.at_table ? t('本桌') : known.has(x.id) ? t('可问规则') : t('暂无规则资料')
    return x.available_count > 0 ? t('{{n}} 盒可用', { n: x.available_count }) : t('暂无可用')
  }
  const lit = (x: TitleBrief) => (known ? known.has(x.id) : x.available_count > 0)

  const shelf = list?.reduce((n, x) => n + x.available_count, 0) ?? 0

  return (
    <View className='page c02 c19'>
      <View className='c02__search'>
        <Icon name='search' size={36} />
        <Input className='c02__input' placeholder={t('搜索名称')} confirmType='search' value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={load} />
      </View>
      <View className='chips chips--scroll'>
        <Text className='chip' onClick={() => setShowFilters(!showFilters)}>
          {t('筛选 ▾')}
        </Text>
        {PLAYERS.slice(0, 4).map((v) => (
          <Text key={v} className={`chip ${playerCount === v ? 'chip--on' : ''}`} onClick={() => setPlayers(playerCount === v ? undefined : v)}>
            {t('{{n}} 人局', { n: v })}
          </Text>
        ))}
        {filterCount > 0 && (
          <Text
            className='chip chip--clear'
            onClick={() => {
              setPlayers(undefined)
              setDifficulty(undefined)
              setDuration(undefined)
              setMechanics([])
            }}
          >
            {t('清除')}
          </Text>
        )}
      </View>
      {showFilters && (
        <View className='card'>
          <Chips label={t('人数')} values={PLAYERS} value={playerCount} text={(v) => t('{{n}}人', { n: v })} onChange={setPlayers} />
          <Chips label={t('难度≤')} values={DIFFICULTY} value={maxDifficulty} text={(v) => `${v}`} onChange={setDifficulty} />
          <Chips label={t('时长≤')} values={DURATION} value={maxDuration} text={(v) => t('{{n}}分', { n: v })} onChange={setDuration} />
          <View className='chips'>
            <Text className='muted'>{t('机制')}</Text>
            {terms.map((x) => (
              <Text key={x.id} className={`chip ${mechanics.includes(x.id) ? 'chip--on' : ''}`} onClick={() => toggleMechanic(x.id)}>
                {x.name}
              </Text>
            ))}
          </View>
        </View>
      )}
      {list && (
        <View className='muted c02__total c19__total'>
          {playerCount ? `${t('{{n}} 人局', { n: playerCount })} · ` : ''}
          {t('共 {{n}} 款 · 在架 {{shelf}} 盒', { n: list.length, shelf })}
        </View>
      )}
      {list?.length === 0 && (
        <View className='card center muted'>
          <Text>{t('没有符合条件的桌游')}</Text>
        </View>
      )}
      <View className='c02__grid'>
        {list?.map((it) => (
          <View key={it.id} className={`game-item ${known && !lit(it) ? 'game-item--off' : ''}`} onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${it.id}`)}>
            {it.cover_url ? (
              <Image className='game-item__cover' src={it.cover_url} mode='aspectFill' lazyLoad />
            ) : (
              <View className='game-item__cover game-item__cover--empty'>{it.name.slice(0, 1)}</View>
            )}
            <Text className={`game-item__avail ${lit(it) ? '' : 'game-item__avail--none'}`}>{badge(it)}</Text>
            <View className='game-item__body'>
              <Text className='game-item__name'>
                {it.name}
                {it.kind === 'EXPANSION' ? t('（扩展）') : ''}
              </Text>
              <Text className='c19__meta c02-line'>
                {players(it)} · {t('{{n}} 分钟', { n: it.duration_min })}
              </Text>
              <Text className='c19__meta c02-line c02-stars'>{stars(it.difficulty)}</Text>
            </View>
          </View>
        ))}
      </View>
    </View>
  )
}
