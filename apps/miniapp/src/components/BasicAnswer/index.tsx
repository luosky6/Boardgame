import { dictLabel, dictOptions } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { useState } from 'react'
import { nav } from '@/adapters'
import Cover from '@/components/Cover'
import Icon from '@/components/Icon'
import { N_, useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { minutesText, TOPICS, type BasicGame, type BasicGames, type BasicHours, type BasicOut, type BasicPrices, type BasicQuery, type Level, type Topic } from '@/services/basic'
import { query, span } from '@/services/games'
import { yuan } from '@/services/money'
import { scanAndOpen } from '@/services/scanOpen'
import { clockText } from '@/services/timer'
import './index.scss'

interface Props {
  out: BasicOut
  topics: Topic[]
  /** 问另一类：作为新的一问 */
  onAsk: (topic: Topic) => void
  /** 改条件、换一批：就地更新这一条 */
  onRefine: (q: BasicQuery) => void
  /** 能问规则的作品；给了就把其余的标灰 */
  ruled?: Set<string>
}

type Picks = Pick<BasicQuery, 'players' | 'minutes' | 'level'>
const PLAYERS = [1, 2, 3, 4, 5, 6, 7]
const MINUTES = [30, 60, 120]
/** 整数元不带 .00 */
const money = (fen: number) => yuan(fen).replace(/\.00$/, '')
const RELAX: Record<string, string> = { players: N_('人数不限'), minutes: N_('时长不限'), level: N_('难度不限') }

/** 基础查询的回答（S26）。内容直接来自门店数据，不是 AI 生成，所以不标注、不收反馈。 */
export default function BasicAnswer({ out, topics, onAsk, onRefine, ruled }: Props) {
  const { t } = useT()

  const head = (title: string, text?: string) => (
    <>
      <Text className='rules__conclusion'>{title}</Text>
      {text && <Text className='rules__text'>{text}</Text>}
    </>
  )
  const others = (
    <View className='chips basic__topics'>
      {topics.map((x) => (
        <Text key={x} className='chip' onClick={() => onAsk(x)}>
          {t(TOPICS[x].name)}
        </Text>
      ))}
    </View>
  )

  switch (out.kind) {
    case 'GAME_FORM':
      return <GameForm start={{}} onDone={onRefine} />
    case 'GAMES':
      return out.games ? <Games games={out.games} onRefine={onRefine} ruled={ruled} /> : null
    case 'TABLES': {
      const x = out.tables
      if (!x) return null
      return (
        <View>
          {head(
            x.free ? t('有 {{count}} 张空桌', { count: x.free }) : t('暂时没有空桌'),
            t('共 {{count}} 张桌，情况随时变化，到店后由店员安排。', { count: x.total })
          )}
          <View className='basic__rows'>
            {x.sizes.map((s) => (
              <View key={s.capacity} className='basic__row'>
                <Text>{t('{{count}} 人桌', { count: s.capacity })}</Text>
                <Text className='basic__strong'>{t('{{count}} 张', { count: s.free })}</Text>
              </View>
            ))}
          </View>
          <View className='rules__ops'>
            <View className='btn btn--primary btn--small' onClick={() => nav.to(ROUTES.customer.ReserveNew)}>
              {t('预约桌位')}
            </View>
            <View className='btn btn--ghost btn--small' onClick={() => nav.switchTab(ROUTES.customer.C01Home)}>
              {t('查看门店地图')}
            </View>
          </View>
        </View>
      )
    }
    case 'HOURS':
      return out.hours ? <Hours hours={out.hours} /> : null
    case 'PRICES':
      return out.prices?.rows.length ? <Prices prices={out.prices} /> : <View>{head(t('暂无价格信息'), t('具体收费请咨询店员。'))}</View>
    case 'TITLE':
    case 'RULES_LOCKED':
      return (
        <View>
          {out.kind === 'TITLE'
            ? head(t('找到这款桌游'))
            : out.seated
              ? head(t('暂时无法查询规则'), t('请联系店员协助。'))
              : head(t('入桌后可查询规则'), t('店员登记入桌后，在这里直接提问即可。'))}
          {out.kind === 'RULES_LOCKED' && !out.seated && (
            <View className='rules__ops'>
              <View className='btn btn--primary btn--small' onClick={() => void scanAndOpen(false)}>
                {t('扫桌码入桌')}
              </View>
            </View>
          )}
          {out.title && <GameRow game={out.title} ruled={ruled} />}
          <Text className='rules__label basic__gap'>{t('其他可查询的内容')}</Text>
          {others}
        </View>
      )
    default:
      return (
        <View>
          {head(t('暂时无法回答'), t('目前可以查询下面几类。'))}
          {others}
        </View>
      )
  }
}

function GameRow({ game, ruled }: { game: BasicGame; ruled?: Set<string> }) {
  const { t } = useT()
  const off = !!ruled && !ruled.has(game.title_id)
  const people = span(game)
  return (
    <View className={`list__row ${off ? 'basic__row--off' : ''}`} onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${game.title_id}`)}>
      <Cover name={game.name} url={game.cover_url} />
      <View className='list__main'>
        <Text className='list__title'>{game.name}</Text>
        <Text className='muted'>{t('{{people}} 人 · {{n}} 分钟', { people, n: game.duration_min })}</Text>
        {off && <Text className='muted'>{t('暂无规则资料')}</Text>}
      </View>
      <Text className={game.available_count ? 'basic__ok' : 'basic__off'}>
        {game.available_count ? t('在架 {{count}} 盒', { count: game.available_count }) : t('暂不在架')}
      </Text>
    </View>
  )
}

function Games({ games, onRefine, ruled }: { games: BasicGames; onRefine: Props['onRefine']; ruled?: Set<string> }) {
  const { t } = useT()
  const [editing, setEditing] = useState(false)
  const picks: Picks = { players: games.players ?? undefined, minutes: games.minutes ?? undefined, level: games.level ?? undefined }
  const search = (q: BasicQuery) => onRefine({ topic: 'GAMES', browse: true, ...q })
  if (editing)
    return (
      <GameForm
        start={picks}
        onDone={(q) => {
          setEditing(false)
          onRefine(q)
        }}
      />
    )
  const tags = [
    picks.players && t('{{count}} 人', { count: picks.players }),
    picks.minutes && minutesText(picks.minutes),
    picks.level && dictLabel('rul.level', picks.level)
  ].filter(Boolean) as string[]
  return (
    <View>
      <Text className='rules__conclusion'>{games.total ? t('有 {{count}} 款合适', { count: games.total }) : t('没有符合的桌游')}</Text>
      {/* 条件直接可点，点了就地修改 */}
      <View className='chips basic__tags' onClick={() => setEditing(true)}>
        {(tags.length ? tags : [t('不限条件')]).map((x) => (
          <Text key={x} className='chip chip--on'>
            {x}
          </Text>
        ))}
      </View>
      {games.items.map((g) => (
        <GameRow key={g.title_id} game={g} ruled={ruled} />
      ))}
      {!games.total && games.relax.length > 0 && (
        <>
          <Text className='rules__text'>{t('放宽下面任一条件后有结果。')}</Text>
          {games.relax.map((r) => (
            <View key={r.drop} className='list__row' onClick={() => search({ ...picks, [r.drop]: undefined })}>
              <View className='list__main'>
                <Text className='list__title'>{t(RELAX[r.drop])}</Text>
                <Text className='muted'>{t('有 {{count}} 款', { count: r.count })}</Text>
              </View>
              <Icon name='chev' size={32} className='basic__chev' />
            </View>
          ))}
        </>
      )}
      <View className='rules__ops'>
        {games.total > games.items.length && (
          <View className='btn btn--ghost btn--small' onClick={() => search({ ...picks, offset: games.next_offset })}>
            {t('换一批')}
          </View>
        )}
        <View className='btn btn--ghost btn--small' onClick={() => nav.to(ROUTES.customer.C19AllGames + query({ ask: ruled ? 1 : undefined, players: picks.players }))}>
          {t('在桌游库查看')}
        </View>
      </View>
    </View>
  )
}

function GameForm({ start, onDone }: { start: Picks; onDone: Props['onRefine'] }) {
  const { t } = useT()
  const [picks, setPicks] = useState<Picks>(start)
  // 打字识别出来的条件可能不在预设里，补一个选项，免得看起来没选中
  const withOwn = (all: number[], own?: number) => (own && !all.includes(own) ? [...all, own].sort((a, b) => a - b) : all)
  const group = <K extends keyof Picks>(key: K, label: string, options: [Picks[K], string][], even = false) => (
    <>
      <Text className='rules__label basic__gap'>{label}</Text>
      <View className={`chips basic__options ${even ? 'basic__options--even' : ''}`}>
        {options.map(([value, text]) => (
          <Text key={text} className={`chip ${picks[key] === value ? 'chip--on' : ''}`} onClick={() => setPicks((p) => ({ ...p, [key]: value }))}>
            {text}
          </Text>
        ))}
      </View>
    </>
  )
  return (
    <View>
      <Text className='rules__conclusion'>{t('按条件挑选')}</Text>
      {group('players', t('人数'), [...withOwn(PLAYERS, start.players).map((n): [number, string] => [n, `${n}`]), [undefined, t('不限')]], true)}
      {group('minutes', t('时长'), [...withOwn(MINUTES, start.minutes).map((n): [number, string] => [n, minutesText(n)]), [undefined, t('不限')]])}
      {group('level', t('难度'), [...dictOptions<Level>('rul.level').map((x): [Level, string] => [x.value, x.label]), [undefined, t('不限')]])}
      <View className='rules__ops'>
        <View className='btn btn--primary btn--small' onClick={() => onDone({ topic: 'GAMES', browse: true, ...picks })}>
          {t('查看结果')}
        </View>
      </View>
    </View>
  )
}

function Hours({ hours }: { hours: BasicHours }) {
  const { t } = useT()
  if (!hours.open_today || !hours.opens_at || !hours.closes_at) return <Text className='rules__conclusion'>{t('今天不营业')}</Text>
  const from = clockText(hours.opens_at)
  const to = clockText(hours.closes_at)
  const early = Date.now() < Date.parse(hours.opens_at)
  return (
    <View>
      <Text className='rules__conclusion'>
        {hours.open_now ? t('营业至 {{time}}', { time: to }) : early ? t('{{time}} 开始营业', { time: from }) : t('今天已打烊')}
      </Text>
      <Text className='rules__text'>{to <= from ? t('今天 {{from}} – 次日 {{to}}', { from, to }) : t('今天 {{from}} – {{to}}', { from, to })}</Text>
    </View>
  )
}

function Prices({ prices }: { prices: BasicPrices }) {
  const { t } = useT()
  const cell = (r: BasicPrices['rows'][number]['workday']) =>
    r && r.hourly_fen != null ? (
      <View className='basic__cell'>
        <Text>
          <Text className='basic__price'>{money(r.hourly_fen)}</Text>
          {t(' / 时')}
        </Text>
        {r.cap_fen != null && <Text className='muted'>{t('封顶 {{money}}', { money: money(r.cap_fen) })}</Text>}
      </View>
    ) : (
      <Text className='basic__cell'>—</Text>
    )
  const extra = [
    prices.start_minutes && t('最少按 {{n}} 分钟计。', { n: prices.start_minutes }),
    prices.overtime &&
      (prices.overtime.mode === 'HOURLY'
        ? t('打烊后加班费每小时 {{money}}。', { money: money(prices.overtime.fen) })
        : t('打烊后加收 {{money}}。', { money: money(prices.overtime.fen) })),
    prices.note
  ].filter(Boolean) as string[]
  return (
    <View>
      <Text className='rules__conclusion'>{t('按人、按时长计费')}</Text>
      <View className='basic__table'>
        <View className='basic__tr basic__tr--head'>
          <Text className='basic__type' />
          <Text className='basic__cell'>{t('工作日')}</Text>
          <Text className='basic__cell'>{t('周末节假日')}</Text>
        </View>
        {prices.rows.map((r) => (
          <View key={r.table_type} className='basic__tr'>
            <Text className='basic__type'>{r.table_type}</Text>
            {cell(r.workday)}
            {cell(r.holiday)}
          </View>
        ))}
      </View>
      {extra.map((x) => (
        <Text key={x} className='rules__text basic__extra'>
          {x}
        </Text>
      ))}
      <Text className='basic__foot'>
        {prices.today === 'WORKDAY' ? t('今天按工作日计费，实际费用以前台结账为准。') : t('今天按周末节假日计费，实际费用以前台结账为准。')}
      </Text>
    </View>
  )
}
