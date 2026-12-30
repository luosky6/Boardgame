import { Image, Input, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { nav, toast, track } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import Icon from '@/components/Icon'
import Sheet from '@/components/Sheet'
import { ROUTES } from '@/routes'
import { useT } from '@/i18n'
import { call, errorText } from '@/services/api'
import { categoryOptions, matches, mechanicOptions, sheetCount, subOptions, type GameFilter } from '@/services/gameFilter'
import { players, query, stars, type Term, type TitleBrief } from '@/services/games'
import { rules, type RuleGame } from '@/services/rules'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const PLAYERS = [1, 2, 3, 4, 5, 6, 7, 8]
const DIFFICULTY = [1, 2, 3, 4]
const DURATION = [30, 60, 90, 120]

/** 一栏单选：标题单独一行，选项等宽排列；再点一次取消 */
function Options(props: { label: string; values: number[]; value?: number; text: (v: number) => string; onChange: (v?: number) => void }) {
  return (
    <View className='c19-opts'>
      <Text className='c19-opts__label'>{props.label}</Text>
      <View className='c19-opts__grid'>
        {props.values.map((v) => (
          <Text key={v} className={`c19-opt ${props.value === v ? 'c19-opt--on' : ''}`} onClick={() => props.onChange(props.value === v ? undefined : v)}>
            {props.text(v)}
          </Text>
        ))}
      </View>
    </View>
  )
}

/**
 * 全部桌游（S16；分类和筛选 S54）：搜索（名称、别名、编号）；大类和细分两行直接点；人数、难度、时长、机制在底部弹层。
 * 列表按搜索词取一次，条件在本地筛，款数立即变化。不需要登录；不含即将到店的作品（后端过滤）。
 * 从桌游助手来选桌游时带 ask=1：不列扩展，能问规则的排前面，没有规则资料的标灰（仍能看详情）。
 * 从 C-02 首页进入时可带参数 q（搜索词）、players（人数）、filters=1（打开筛选弹层）。
 */
export default function C19AllGames() {
  usePageView('C-19')
  const { t } = useT()
  const { params } = useRouter()
  const [q, setQ] = useState(params.q ? decodeURIComponent(params.q) : '')
  const [f, setF] = useState<GameFilter>({ players: params.players ? Number(params.players) : undefined, mechanics: [] })
  const set = (patch: Partial<GameFilter>) => setF((x) => ({ ...x, ...patch }))
  const [terms, setTerms] = useState<Term[]>([])
  const [items, setItems] = useState<TitleBrief[]>()
  /** 上一次查询用的是不是空搜索（埋点只记有没有搜索词） */
  const searched = useRef(false)
  const latest = useRef(0)
  const asking = params.ask === '1'
  /** 能问规则的桌游（按作品）；空 = 不用标 */
  const [known, setKnown] = useState<Map<string, RuleGame>>()
  const [open, setOpen] = useState(params.filters === '1')

  const load = useCallback(async () => {
    const run = ++latest.current
    try {
      const found = await call<TitleBrief[]>('/api/v1/gam/titles' + query({ q: q.trim() || undefined }))
      if (run !== latest.current) return
      searched.current = !!q.trim()
      setItems(found)
    } catch (e) {
      if (run === latest.current) toast(errorText(e))
    }
  }, [q])

  useDidShow(() => {
    if (asking)
      rules
        .games()
        .then((r) => setKnown(r.enabled ? new Map(r.games.map((g) => [g.title_id, g])) : undefined))
        .catch(() => undefined)
    call<Term[]>('/api/v1/gam/vocabulary')
      .then(setTerms)
      .catch(() => undefined)
  })
  // 进页面查一次；之后在搜索框确认时查
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => void load(), [])

  const pool = useMemo(() => (asking ? items?.filter((x) => x.kind !== 'EXPANSION') : items) ?? [], [asking, items])
  const found = useMemo(() => pool.filter((x) => matches(x, f)), [pool, f])
  const categories = categoryOptions(pool, terms, f)
  const subs = subOptions(pool, terms, f)
  const mechanics = mechanicOptions(pool)

  useEffect(() => {
    if (!items) return
    // 只记筛选条件和结果数，不记搜索原文（tracking.md §3）
    track.track('game_search', {
      has_query: searched.current,
      category: !!f.category,
      subcategory: !!f.sub,
      players: f.players ?? null,
      difficulty: f.difficulty ?? null,
      max_duration: f.maxDuration ?? null,
      mechanics: f.mechanics.length,
      results: found.length
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, f])

  const difficultyText = (v: number) => [t('入门'), t('轻度'), t('中度'), t('重度及以上')][v - 1]
  const toggleMechanic = (m: string) => set({ mechanics: f.mechanics.includes(m) ? f.mechanics.filter((x) => x !== m) : [...f.mechanics, m] })
  const count = sheetCount(f)
  /** 弹层里选中的条件，显示在列表上方，点一下去掉 */
  const applied = [
    ...(f.players ? [{ text: t('{{n}} 人', { n: f.players }), off: () => set({ players: undefined }) }] : []),
    ...(f.difficulty ? [{ text: difficultyText(f.difficulty), off: () => set({ difficulty: undefined }) }] : []),
    ...(f.maxDuration ? [{ text: t('{{n}} 分钟内', { n: f.maxDuration }), off: () => set({ maxDuration: undefined }) }] : []),
    ...f.mechanics.map((m) => ({ text: m, off: () => toggleMechanic(m) }))
  ]
  const clear = () => set({ players: undefined, difficulty: undefined, maxDuration: undefined, mechanics: [] })

  // 本桌的 → 能问规则的 → 其余，各组内保持原来的顺序
  const rank = (x: TitleBrief) => (known?.get(x.id)?.at_table ? 0 : known?.has(x.id) ? 1 : 2)
  const list = asking ? [...found].sort((a, b) => rank(a) - rank(b)) : found
  const badge = (x: TitleBrief) => {
    if (known) return known.get(x.id)?.at_table ? t('本桌') : known.has(x.id) ? t('可问规则') : t('暂无规则资料')
    return x.available_count > 0 ? t('{{n}} 盒可用', { n: x.available_count }) : t('暂无可用')
  }
  const lit = (x: TitleBrief) => (known ? known.has(x.id) : x.available_count > 0)
  const shelf = list.reduce((n, x) => n + x.available_count, 0)

  return (
    <View className='page c19'>
      <View className='c19__search'>
        <Icon name='search' size={36} />
        <Input className='c19__input' placeholder={t('搜索名称')} confirmType='search' value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={load} />
      </View>

      {categories.length > 0 && (
        <View className='c19-tabs'>
          {[{ id: undefined, name: t('全部') }, ...categories].map((c) => (
            <Text key={c.id ?? 'all'} className={`c19-tab ${f.category === c.id ? 'c19-tab--on' : ''}`} onClick={() => set({ category: c.id, sub: undefined })}>
              {c.name}
            </Text>
          ))}
        </View>
      )}
      {subs.length > 0 && (
        <View className='c19-subs'>
          {subs.map((s) => (
            <Text key={s.id} className={`c19-sub ${f.sub === s.id ? 'c19-sub--on' : ''}`} onClick={() => set({ sub: f.sub === s.id ? undefined : s.id })}>
              {s.name} {s.count}
            </Text>
          ))}
        </View>
      )}

      {items && (
        <View className='c19__bar'>
          <Text className='c19__total'>{t('共 {{n}} 款 · 在架 {{shelf}} 盒', { n: list.length, shelf })}</Text>
          <Text className={`c19__filter ${count ? 'c19__filter--on' : ''}`} onClick={() => setOpen(true)}>
            {count ? t('筛选 · {{n}}', { n: count }) : t('筛选 ▾')}
          </Text>
        </View>
      )}
      {applied.length > 0 && (
        <View className='c19__applied'>
          {applied.map((a) => (
            <Text key={a.text} className='c19-sub c19-sub--on' onClick={a.off}>
              {a.text} ✕
            </Text>
          ))}
        </View>
      )}

      {items && list.length === 0 && (
        <View className='card center muted'>
          <Text>{t('没有符合条件的桌游')}</Text>
        </View>
      )}
      <View className='c19__grid'>
        {list.map((it) => (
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
              <Text className='c19__meta'>
                {players(it)} · {t('{{n}} 分钟', { n: it.duration_min })}
              </Text>
              <Text className='c19__meta c19__stars'>{stars(it.difficulty)}</Text>
            </View>
          </View>
        ))}
      </View>

      <Sheet dim open={open} onClose={() => setOpen(false)}>
        <View className='c19-sheet'>
          <Text className='c19-sheet__title'>{t('筛选')}</Text>
          <Options label={t('人数')} values={PLAYERS} value={f.players} text={(v) => t('{{n}} 人', { n: v })} onChange={(v) => set({ players: v })} />
          <Options label={t('难度')} values={DIFFICULTY} value={f.difficulty} text={difficultyText} onChange={(v) => set({ difficulty: v })} />
          <Options label={t('时长')} values={DURATION} value={f.maxDuration} text={(v) => t('{{n}} 分钟内', { n: v })} onChange={(v) => set({ maxDuration: v })} />
          {mechanics.length > 0 && (
            <View className='c19-opts'>
              <Text className='c19-opts__label'>{t('机制（可多选，全部满足）')}</Text>
              <View className='c19-opts__wrap'>
                {mechanics.map((m) => (
                  <Text key={m} className={`c19-opt ${f.mechanics.includes(m) ? 'c19-opt--on' : ''}`} onClick={() => toggleMechanic(m)}>
                    {m}
                  </Text>
                ))}
              </View>
            </View>
          )}
        </View>
        <View className='c19-sheet__foot'>
          <View className='btn btn--soft' onClick={clear}>
            {t('清除')}
          </View>
          <View className='btn btn--primary c19-sheet__go' onClick={() => setOpen(false)}>
            {t('查看 {{n}} 款', { n: list.length })}
          </View>
        </View>
      </Sheet>
    </View>
  )
}
