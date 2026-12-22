import { Text, View } from '@tarojs/components'
import BasicAnswer from '@/components/BasicAnswer'
import { N_, useT } from '@/i18n'
import type { AgentCard, AgentOut } from '@/services/agt'
import type { BasicQuery, Topic } from '@/services/basic'
import { yuan } from '@/services/money'
import { clockText } from '@/services/timer'
import ConfirmCard from './ConfirmCard'
import './index.scss'

interface Props {
  out: AgentOut
  topics: Topic[]
  onAsk: (topic: Topic) => void
  onRefine: (q: BasicQuery) => void
}

type Row = Record<string, unknown>
const rows = (v: unknown): Row[] => (Array.isArray(v) ? (v as Row[]) : [])
const str = (v: unknown) => (v === null || v === undefined ? '' : String(v))
const num = (v: unknown) => (typeof v === 'number' ? v : 0)

const COPY_STATUS: Record<string, string> = {
  ON_SHELF: N_('在架'),
  ON_TABLE: N_('在桌'),
  TO_RESHELVE: N_('待归位'),
  INSPECTION: N_('检查中'),
  MAINTENANCE: N_('维护中'),
  RENTED: N_('已租出'),
  RETIRED: N_('已退役')
}
/** S27c 经营分析：数据来源卡片的报表名（和后台页面名称一致） */
const REPORT: Record<string, string> = {
  OVERVIEW: N_('店铺状况'),
  OPS: N_('运营报表'),
  CHANNELS: N_('渠道报表'),
  FORECAST: N_('经营预测'),
  PAYBACK: N_('桌游回本'),
  PURCHASE: N_('采购建议')
}
const RSV_STATUS: Record<string, string> = { PENDING: N_('待确认'), CONFIRMED: N_('已确认') }

/** 到达上限时的说明。后端只给原因码，文字按界面语言显示 */
const STOPPED: Record<string, string> = {
  STEPS: N_('这个问题步骤太多，先停在这里。可以换个说法，或者分开问。'),
  TIME: N_('查询用时太长，先停在这里，请稍后再试。'),
  BUDGET: N_('今天的助手额度用完了，需要的话请找店员。'),
  ERROR: N_('助手暂时出了点问题，请稍后再试，或者找店员。')
}

/**
 * 门店助手的回答（S27a）：模型写的一段话 + 按顺序的工具结果卡片。
 * 卡片里的数字直接来自门店数据；规则卡片原样显示规则问答的结论、回答和出处。
 */
export default function AgentAnswer({ out, topics, onAsk, onRefine }: Props) {
  const { t } = useT()
  // 停下来时后端也会在文字末尾附上中文说明；界面换成当前语言的说明
  const text = out.stopped ? out.text.split('\n').slice(0, -1).join('\n') : out.text
  return (
    <View className='agent'>
      {out.cards.map((c, i) => (
        <View key={i} className='agent__card'>
          <CardView card={c} topics={topics} onAsk={onAsk} onRefine={onRefine} />
        </View>
      ))}
      {text && (
        <Text className='rules__text agent__text' userSelect>
          {text}
        </Text>
      )}
      {out.stopped && <Text className='agent__stopped'>{t(STOPPED[out.stopped] ?? STOPPED.ERROR)}</Text>}
      <Text className='rules__tip'>{t('文字说明由 AI 生成，卡片内容来自门店数据；请勿输入个人信息')}</Text>
    </View>
  )
}

function CardView({ card, topics, onAsk, onRefine }: { card: AgentCard } & Omit<Props, 'out'>) {
  const { t } = useT()
  const d = (card.data ?? {}) as Row
  const head = (title: string, text?: string) => (
    <>
      <Text className='rules__conclusion'>{title}</Text>
      {text && <Text className='rules__text'>{text}</Text>}
    </>
  )
  const list = (items: [string, string][]) => (
    <View className='basic__rows'>
      {items.map(([a, b], i) => (
        <View key={i} className='basic__row'>
          <Text>{a}</Text>
          <Text className='basic__strong'>{b}</Text>
        </View>
      ))}
    </View>
  )

  switch (card.kind) {
    case 'BASIC':
      return card.basic ? <BasicAnswer out={card.basic} topics={topics} onAsk={onAsk} onRefine={onRefine} /> : null
    case 'RULE': {
      const m = card.rule
      if (!m) return null
      return (
        <View>
          {head(m.conclusion || t('规则回答'), m.answer)}
          {m.cites.length > 0 && <Text className='muted agent__cites'>{t('依据：{{cites}}', { cites: m.cites.join(t('、')) })}</Text>}
        </View>
      )
    }
    case 'GAME':
      return (
        <View>
          {head(str(d.name), t('{{people}} 人 · {{n}} 分钟', { people: str(d.players), n: num(d.minutes) }))}
          {list([
            [t('在架'), t('{{count}} 盒', { count: num(d.on_shelf) })],
            [t('在桌'), t('{{count}} 盒', { count: num(d.on_table) })]
          ])}
        </View>
      )
    case 'MY_PLAY':
      return (
        <View>
          {head(t('{{table}} 桌 · 已玩 {{n}} 分钟', { table: str(d.table_code), n: num(d.minutes) }), t('{{time}} 开始', { time: clockText(str(d.started_at)) }))}
          {rows(d.items).length > 0 && list(rows(d.items).map((x) => [`${str(x.name)} × ${num(x.qty)}`, yuan(num(x.unit_price_fen) * num(x.qty))]))}
          <Text className='muted'>{t('桌费在结账时由前台计算')}</Text>
        </View>
      )
    case 'MY_RESERVATIONS': {
      const rs = rows(d.reservations)
      const ps = rows(d.parties)
      if (!rs.length && !ps.length) return head(t('暂无预约和拼团'))
      return (
        <View>
          {head(t('我的预约和拼团'))}
          {list([
            ...rs.map((r): [string, string] => [
              t('{{time}} · {{count}} 人', { time: clockText(str(r.start_at)), count: num(r.party_size) }),
              t(RSV_STATUS[str(r.status)] ?? str(r.status))
            ]),
            ...ps.map((p): [string, string] => [t('{{time}} 拼团', { time: clockText(str(p.start_at)) }) + (p.title ? ` · ${str(p.title)}` : ''), str(p.members)])
          ])}
        </View>
      )
    }
    case 'MY_POINTS':
      return d.enabled === false
        ? head(t('门店暂未开启积分'))
        : head(
            t('积分 {{n}}', { n: num(d.balance) }),
            num(d.expiring_soon) ? t('{{days}} 天内有 {{n}} 积分将过期', { days: num(d.expiring_days), n: num(d.expiring_soon) }) : undefined
          )
    case 'BOARD':
      return (
        <View>
          {head(t('空桌 {{free}} / {{total}}', { free: num(d.free), total: num(d.total) }))}
          {list(
            rows(d.busy).map((b) => [
              t('{{table}} 桌 · {{count}} 人', { table: str(b.table), count: num(b.players) }),
              b.checking_out ? t('结账中') : b.minutes === null ? '' : t('{{n}} 分钟', { n: num(b.minutes) })
            ])
          )}
        </View>
      )
    case 'WHEREABOUTS':
      return (
        <View>
          {head(str(d.name))}
          {list(
            rows(d.copies).map((c) => [
              str(c.code),
              [t(COPY_STATUS[str(c.status)] ?? str(c.status)), c.table ? t('{{table}} 桌', { table: str(c.table) }) : str(c.shelf)].filter(Boolean).join(' · ')
            ])
          )}
        </View>
      )
    case 'TICKETS': {
      const open = rows(d.open)
      if (!open.length) return head(t('没有待领取的工单'))
      return (
        <View>
          {head(t('待领取工单 {{count}} 个', { count: open.length }))}
          {list(open.map((x) => [[str(x.table), str(x.copy)].filter(Boolean).join(' · ') || str(x.type), t('等了 {{n}} 分钟', { n: num(x.waiting_minutes) })]))}
        </View>
      )
    }
    case 'RESHELVE': {
      const cs = rows(d.copies)
      if (!cs.length) return head(t('没有待归位的桌游'))
      return (
        <View>
          {head(t('待归位 {{count}} 盒', { count: cs.length }))}
          {list(cs.map((c) => [`${str(c.code)} ${str(c.name)}`, str(c.shelf)]))}
        </View>
      )
    }
    case 'CONFIRM':
      return <ConfirmCard data={d} />
    case 'ANALYSIS': {
      const name = REPORT[str(d.report)]
      if (!name) return null
      const range = d.start ? t('{{start}} 至 {{end}}', { start: str(d.start), end: str(d.end) }) : t('开业至今')
      return (
        <View className='agent-analysis'>
          {head(t('数据来源：{{name}}', { name: t(name) }), range)}
          <Text className='muted'>{t('数字以后台报表为准；原因分析和建议仅供参考')}</Text>
        </View>
      )
    }
    default:
      return null
  }
}
