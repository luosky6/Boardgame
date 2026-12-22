/**
 * 工作台的条目渲染（S27d，定稿 .ui-final/s27d/final.html）：步骤、回答、分析结果、卡片、入口、提示。
 * 分析结果用指标块 + 纯 SVG 柱状图 / 表格，不引图表库。
 */
import { wbTone } from '../../dicts'
import { dictLabel } from '@boardgame/labels'
import { useState, type ReactNode } from 'react'
import { N_, useT } from '../../i18n'
import { PurchaseCard } from './PurchaseCard'
import { RuleKbCard } from './RuleKbCard'
import { RuleSourcesCard } from './RuleSourcesCard'
import type { CardInput } from './run'
import type { SourceResults } from './sources'
import { cardOf, fenYuan, parseMd, type Block, type CardData, type Entry, type Inline } from './model'

export const TOOL_LABEL: Record<string, string> = {
  pick_games: N_('推荐桌游'),
  free_tables: N_('查空桌'),
  opening_hours: N_('查营业时间'),
  prices: N_('查价格'),
  game_info: N_('查桌游详情'),
  rules_answer: N_('规则问答'),
  table_board: N_('查桌况'),
  game_whereabouts: N_('查桌游位置'),
  open_tickets: N_('查待领取工单'),
  to_reshelve: N_('查待归位'),
  propose_claim_ticket: N_('出卡片：领取工单'),
  propose_reshelve: N_('出卡片：登记归位'),
  analyze_overview: N_('查店铺状况'),
  analyze_ops: N_('查运营报表'),
  analyze_channels: N_('查渠道报表'),
  analyze_forecast: N_('查经营预测'),
  analyze_payback: N_('查桌游回本'),
  analyze_purchase: N_('查采购建议'),
  read_config: N_('读设置'),
  propose_config: N_('出卡片：改设置'),
  read_pricing: N_('读价格版本'),
  propose_pricing_draft: N_('出卡片：价格草稿'),
  list_reservations: N_('查预约'),
  list_exceptions: N_('查异常'),
  audit_log: N_('查审计记录'),
  propose_assign_ticket: N_('出卡片：指派工单'),
  propose_complete_ticket: N_('出卡片：完成工单'),
  propose_dismiss_exception: N_('出卡片：关闭异常'),
  open_page: N_('给页面入口'),
  list_files: N_('查上传的文件'),
  start_job: N_('开始后台任务'),
  read_file: N_('读表格'),
  propose_purchase: N_('出卡片：采购入库'),
  search_rules: N_('搜规则网页'),
  read_rule_page: N_('读规则网页'),
  propose_rule_sources: N_('出卡片：规则来源'),
  list_rule_sources: N_('查已保存的规则来源'),
  propose_rule_kb: N_('出卡片：规则书建库')
}

export const CARD_TITLE: Record<string, string> = {
  CONFIG: N_('修改设置'),
  PRICING_DRAFT: N_('新建价格草稿'),
  ASSIGN_TICKET: N_('指派工单'),
  COMPLETE_TICKET: N_('完成工单'),
  DISMISS_EXCEPTION: N_('关闭异常'),
  CLAIM_TICKET: N_('领取工单'),
  RESHELVE: N_('登记归位'),
  PURCHASE: N_('采购入库'),
  RULE_SOURCES: N_('保存规则来源'),
  RULE_KB: N_('规则书建库')
}

/** 自己带确认按钮的卡片：内容可以改 */
const OWN_BUTTONS = new Set(['PURCHASE', 'RULE_SOURCES', 'RULE_KB'])

const Svg = ({ d, size = 14 }: { d: string; size?: number }) => (
  <svg width={size} height={size} viewBox='0 0 24 24' className='wb-svg'>
    <path d={d} />
  </svg>
)
export const ICON = {
  check: 'M5 12.5l4.5 4.5L19 7.5',
  chev: 'M9 6l6 6-6 6',
  down: 'M6 9l6 6 6-6',
  x: 'M6 6l12 12M18 6L6 18',
  clock: 'M12 4a8 8 0 100 16 8 8 0 000-16zM12 8v4l2.5 2.5',
  chart: 'M4 20h16M7 16v-5M12 16V7M17 16v-8',
  card: 'M4 5h16v14H4zM8 10h8M8 14h5',
  gear: 'M12 9a3 3 0 100 6 3 3 0 000-6zM12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21',
  link: 'M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1',
  plus: 'M12 5v14M5 12h14',
  search: 'M11 4.5a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM20 20l-4-4',
  clip: 'M20 11.5l-7.8 7.8a5 5 0 01-7-7L13 4.5a3.4 3.4 0 014.8 4.8l-7.8 7.8a1.7 1.7 0 01-2.4-2.4l7.2-7.2',
  send: 'M12 19V5M6 11l6-6 6 6',
  stop: 'M7 7h10v10H7z',
  back: 'M15 6l-6 6 6 6',
  panel: 'M3.5 4.5h17v15h-17zM14.5 4.5v15',
  spark: 'M12 3l1.8 4.7 4.7 1.8-4.7 1.8L12 16l-1.8-4.7-4.7-1.8 4.7-1.8z',
  file: 'M7 3.5h7l4 4V20.5H6.5V3.5zM14 3.5V8h4',
  dots: 'M6 12h.01M12 12h.01M18 12h.01'
}
export const Icon = ({ name, size }: { name: keyof typeof ICON; size?: number }) => <Svg d={ICON[name]} size={size} />

// ---------- 文字 ----------

function Inl({ parts }: { parts: Inline[] }) {
  return (
    <>
      {parts.map((p, i) => (p.bold ? <b key={i}>{p.text}</b> : <span key={i}>{p.text}</span>))}
    </>
  )
}

function Md({ blocks }: { blocks: Block[] }) {
  return (
    <>
      {blocks.map((b, i) => {
        if (b.kind === 'p')
          return (
            <p key={i}>
              <Inl parts={b.parts} />
            </p>
          )
        if (b.kind === 'table')
          return (
            <table key={i} className='wb-mini'>
              <thead>
                <tr>
                  {b.head.map((c, j) => (
                    <th key={j}>
                      <Inl parts={c} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((r, j) => (
                  <tr key={j}>
                    {r.map((c, k) => (
                      <td key={k}>
                        <Inl parts={c} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          )
        const Tag = b.kind
        return (
          <Tag key={i}>
            {b.items.map((it, j) => (
              <li key={j}>
                <Inl parts={it} />
              </li>
            ))}
          </Tag>
        )
      })}
    </>
  )
}

export function Answer({ text, unverified, streaming }: { text: string; unverified?: string[]; streaming?: boolean }) {
  const { t } = useT()
  return (
    <div className='wb-ans'>
      <Md blocks={parseMd(text)} />
      {streaming && <span className='wb-cursor' />}
      {!!unverified?.length && (
        <div className='wb-ref'>
          <b>{t('请核对：')}</b>
          {t('有 {{n}} 个数字在报表里找不到（{{list}}），以后台报表为准', { n: unverified.length, list: unverified.join('、') })}
        </div>
      )}
    </div>
  )
}

// ---------- 步骤 ----------

function argText(args: Record<string, unknown>): string {
  if (args.start || args.end) return `${args.start ?? ''} ~ ${args.end ?? ''}`
  const v = Object.values(args).find((x) => typeof x === 'string' || typeof x === 'number')
  return v === undefined ? '' : String(v)
}

export function Steps({ steps, running }: { steps: Entry[]; running?: string | null }) {
  const { t } = useT()
  const [open, setOpen] = useState<number | null>(null)
  if (!steps.length && !running) return null
  return (
    <div className='wb-steps'>
      {steps.map((s) => {
        const d = s.data as { tool: string; args: Record<string, unknown>; outcome: string; error?: string | null; ms: number; shown: string }
        const bad = d.outcome !== 'OK' || !!d.error
        return (
          <div key={s.seq}>
            <button className='wb-step' onClick={() => setOpen(open === s.seq ? null : s.seq)}>
              <span className={`wb-ic ${bad ? 'bad' : 'ok'}`}>
                <Icon name={bad ? 'x' : 'check'} size={12} />
              </span>
              {t(TOOL_LABEL[d.tool] ?? d.tool)}
              <span className='wb-tool'>{argText(d.args ?? {})}</span>
              <span className='wb-sp' />
              {bad && <span className='wb-tag bad'>{d.error ?? d.outcome}</span>}
              <span className='wb-ms'>{t('{{s}} 秒', { s: (d.ms / 1000).toFixed(1) })}</span>
              <Icon name={open === s.seq ? 'down' : 'chev'} />
            </button>
            {open === s.seq && (
              <div className='wb-detail'>
                <span className='wb-muted'>{t('参数')}</span>
                <code>{JSON.stringify(d.args)}</code>
                <span className='wb-muted'>{t('结果')}</span>
                <code>{d.shown}</code>
              </div>
            )}
          </div>
        )
      })}
      {running && (
        <div className='wb-step'>
          <span className='wb-ic run'>
            <Icon name='clock' size={12} />
          </span>
          {t(TOOL_LABEL[running] ?? running)}
          <span className='wb-sp' />
          <span className='wb-ms'>{t('进行中')}</span>
        </div>
      )}
    </div>
  )
}

// ---------- 分析结果 ----------

type Num = Record<string, unknown>
const pctClass = (v: unknown) => (typeof v === 'string' && v.startsWith('-') ? 'down' : typeof v === 'string' && v.startsWith('+') ? 'up' : 'wb-muted')

function Kpi({ label, value, sub }: { label: string; value: ReactNode; sub?: unknown }) {
  const { t } = useT()
  return (
    <div className='wb-kpi'>
      <div className='wb-xs wb-muted'>{label}</div>
      <div className='wb-v'>{value ?? '—'}</div>
      {sub !== undefined && sub !== null && <div className={`wb-sm ${pctClass(sub)}`}>{t('{{v}} 对比上期', { v: String(sub) })}</div>}
    </div>
  )
}

function Bars({ rows }: { rows: { label: string; value: number }[] }) {
  if (!rows.length) return null
  const w = 820
  const slot = w / rows.length
  const bw = Math.min(80, slot * 0.7)
  const max = Math.max(1, ...rows.map((r) => r.value))
  const top = rows.reduce((a, r, i) => (r.value > rows[a].value ? i : a), 0)
  // 柱子多（例如一个月 30 天）时只隔几根标一次日期，数值只标最高的一根
  const every = Math.ceil(rows.length / 10)
  const many = rows.length > 14
  return (
    <svg width='100%' height='110' viewBox={`0 0 ${w} 110`} className='wb-chart'>
      {rows.map((r, i) => {
        const h = Math.max(2, (r.value / max) * 66)
        const x = i * slot + (slot - bw) / 2
        return (
          <g key={i}>
            <rect x={x} y={80 - h} width={bw} height={h} rx={4} fill={i === top ? 'var(--color-brand)' : 'var(--color-brand-light)'} />
            {(!many || i === top) && (
              <text x={x + bw / 2} y={76 - h} textAnchor='middle' className='wb-chart-v'>
                {r.value}
              </text>
            )}
            {i % every === 0 && (
              <text x={x + bw / 2} y={100} textAnchor='middle' className='wb-chart-l'>
                {r.label}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}

/** 一组同样结构的对象 → 表格（键名作表头，交给翻译） */
function AutoTable({ rows }: { rows: Num[] }) {
  const { t } = useT()
  if (!rows.length) return null
  const keys = Object.keys(rows[0]).filter((k) => rows.every((r) => typeof r[k] !== 'object' || r[k] === null))
  return (
    <table className='wb-mini'>
      <thead>
        <tr>
          {keys.map((k) => (
            <th key={k}>{t(COLUMN[k] ?? k)}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.slice(0, 20).map((r, i) => (
          <tr key={i}>
            {keys.map((k) => (
              <td key={k}>{fmtCell(k, r[k])}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

const COLUMN: Record<string, string> = {
  channel: N_('渠道'),
  opens: N_('打开'),
  new_users: N_('新用户'),
  arrived: N_('到店'),
  arrival_rate: N_('到店率'),
  type: N_('类型'),
  created: N_('新建'),
  done: N_('完成'),
  cancelled: N_('取消'),
  wait_minutes: N_('平均等待（分钟）'),
  handle_minutes: N_('平均处理（分钟）'),
  game: N_('桌游'),
  times: N_('上桌次数'),
  day: N_('日期'),
  open: N_('营业'),
  visits: N_('人次'),
  revenue_fen: N_('经营收入'),
  name: N_('名称'),
  payback: N_('回本'),
  cost_fen: N_('成本'),
  income_fen: N_('收入'),
  reason: N_('原因'),
  count: N_('数量')
}

function fmtCell(k: string, v: unknown): ReactNode {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number' && k.endsWith('_fen')) return fenYuan(v)
  if (typeof v === 'boolean') return v ? '✓' : '—' // i18n-exempt 符号
  return String(v)
}

function firstArrays(n: Num): [string, Num[]][] {
  return Object.entries(n).filter(([, v]) => Array.isArray(v) && v.length && typeof v[0] === 'object') as [string, Num[]][]
}

export function ResultView({ entry, report, numbers }: { entry?: Entry; report?: string; numbers?: Num }) {
  const { t } = useT()
  const card = (entry?.data.card as { data?: { report?: string; start?: string; end?: string } } | undefined)?.data
  const rep = report ?? card?.report ?? ''
  const n = (numbers ?? (entry?.data.numbers as Num | undefined) ?? {}) as Num
  const head = (
    <div className='wb-rhead'>
      <span className='wb-b'>{dictLabel('agt.report_kind', rep)}</span>
      <span className='wb-src'>{[n.report || rep ? t('后台·{{report}}', { report: dictLabel('agt.report_kind', rep) }) : '', n.range].filter(Boolean).join(' · ')}</span>
    </div>
  )
  if (rep === 'OVERVIEW' && n.current) {
    const cur = n.current as Num
    const vs = (n.vs_previous ?? {}) as Num
    const prev = (n.previous ?? {}) as Num
    const daily = (cur.daily_visits as { day: string; visits: number }[] | undefined) ?? []
    return (
      <div className='wb-result'>
        {head}
        <div className='wb-kpis'>
          <Kpi label={t('经营收入')} value={fenYuan(Number(cur.revenue_fen ?? 0))} sub={vs.revenue_fen} />
          <Kpi label={t('人次')} value={String(cur.visits ?? '—')} sub={vs.visits} />
          <Kpi label={t('新客')} value={String(cur.new_customers ?? '—')} sub={vs.new_customers} />
          <div className='wb-kpi'>
            <div className='wb-xs wb-muted'>{t('桌位利用率')}</div>
            <div className='wb-v'>{String(cur.table_util ?? '—')}</div>
            <div className='wb-sm wb-muted'>{t('上期 {{v}}', { v: String(prev.table_util ?? '—') })}</div>
          </div>
        </div>
        {daily.length > 1 && (
          <div className='wb-kpi'>
            <div className='wb-xs wb-muted'>{t('每天人次')}</div>
            <Bars rows={daily.map((d) => ({ label: d.day.slice(5), value: d.visits }))} />
          </div>
        )}
        {Array.isArray(cur.top_games) && <AutoTable rows={cur.top_games as Num[]} />}
      </div>
    )
  }
  if (rep === 'CHANNELS') {
    const rows = (n.channels as Num[] | undefined) ?? []
    return (
      <div className='wb-result'>
        {head}
        <div className='wb-kpis three'>
          <Kpi label={t('新用户')} value={String(n.total_new_users ?? '—')} />
          <Kpi label={t('没有来源')} value={String(n.new_users_without_source ?? '—')} />
          <Kpi label={t('渠道数')} value={String(rows.length)} />
        </div>
        {rows.length > 0 && <Bars rows={rows.slice(0, 8).map((r) => ({ label: String(r.channel), value: Number(r.new_users ?? 0) }))} />}
        <AutoTable rows={rows} />
      </div>
    )
  }
  return (
    <div className='wb-result'>
      {head}
      {firstArrays(n).map(([k, rows]) => (
        <AutoTable key={k} rows={rows} />
      ))}
    </div>
  )
}

// ---------- 卡片 ----------

export type CardState = 'PROPOSED' | 'CONFIRMED' | 'CANCELLED' | 'EXPIRED' | 'STALE' | 'FAILED' | 'BUSY'

function CardBody({ c }: { c: CardData }) {
  const { t } = useT()
  const d = c.display as Num
  if (c.action === 'CONFIG') {
    const changes = (d.changes as { field: string; before: unknown; after: unknown }[]) ?? []
    return (
      <>
        <div className='wb-diff'>
          {changes.map((x) => (
            <div key={x.field} className='wb-diffrow'>
              <span>{x.field}</span>
              <span className='old'>{JSON.stringify(x.before)}</span>
              <span className='wb-muted'>→</span>
              <span className='new'>{JSON.stringify(x.after)}</span>
            </div>
          ))}
        </div>
        <span className='wb-xs wb-muted'>
          {t('确认后调用"{{label}}"原有的保存接口，审计里注明来自助手工作台。', { label: t(String(d.label ?? '')) })}
        </span>
      </>
    )
  }
  if (c.action === 'PRICING_DRAFT')
    return (
      <>
        <span>
          {t('草稿名称：{{name}}', { name: String(d.name) })}
          {d.base ? t('（基于现行版本"{{base}}"）', { base: String(d.base) }) : ''}
        </span>
        <code className='wb-code'>{JSON.stringify(d.config, null, 1)}</code>
        <span className='wb-xs wb-muted'>{t('只保存为草稿，现行价格不变；发布要到价格版本页面。')}</span>
      </>
    )
  const rows: [string, unknown][] = [
    [t('桌号'), d.table],
    [t('类型'), d.type ? dictLabel('ops.ticket_type', String(d.type)) : undefined],
    [t('店员'), d.staff],
    [t('原因'), d.reason],
    [t('金额'), typeof d.amount_fen === 'number' ? fenYuan(d.amount_fen) : undefined],
    [t('已等待'), typeof d.waiting_minutes === 'number' ? t('{{n}} 分钟', { n: d.waiting_minutes }) : undefined]
  ]
  return (
    <div className='wb-kv'>
      {rows
        .filter(([, v]) => v !== undefined && v !== null)
        .map(([k, v]) => (
          <span key={k}>
            <span className='wb-muted'>{k}</span> {String(v)}
          </span>
        ))}
    </div>
  )
}

// 卡片存下来的状态（待确认、已完成、已取消）在字典 agt.card_status；这里是页面自己判断出来的
const LOCAL_STATE: Partial<Record<CardState, [string, string]>> = {
  EXPIRED: ['gray', N_('已过期')],
  STALE: ['bad', N_('设置已被改过')],
  FAILED: ['bad', N_('执行失败')],
  BUSY: ['brand', N_('执行中…')]
}

export function CardView({
  entry,
  state,
  error,
  errorLine,
  results,
  note,
  onConfirm,
  onCancel,
  readOnly
}: {
  entry: Entry
  state: CardState
  error?: string
  errorLine?: number
  results?: SourceResults
  note?: string
  onConfirm: (input?: CardInput) => void
  onCancel: () => void
  readOnly?: boolean
}) {
  const { t } = useT()
  const c = cardOf(entry)
  if (!c) return null
  const local = LOCAL_STATE[state]
  const cls = local ? local[0] : wbTone('agt.card_status', state)
  const label = local ? t(local[1]) : dictLabel('agt.card_status', state)
  const left = Math.max(0, Math.round((new Date(String(entry.data.expires ?? '')).getTime() - Date.now()) / 60_000))
  const pending = state === 'PROPOSED'
  return (
    <div className={`wb-card${pending ? ' pending' : ''}`}>
      <div className='wb-chd'>
        <Icon name='gear' size={16} />
        <span className='wb-ct'>{t(CARD_TITLE[c.action] ?? c.action)}</span>
        <span className={`wb-tag ${cls}`}>{pending ? t('待确认 · 还剩 {{n}} 分钟', { n: left }) : label}</span>
      </div>
      <div className='wb-cbd'>
        {c.action === 'PURCHASE' ? (
          <PurchaseCard
            c={c}
            editable={(pending || state === 'FAILED') && !readOnly}
            retry={state === 'FAILED'}
            done={state === 'CONFIRMED'}
            errorLine={errorLine}
            onConfirm={(order) => onConfirm({ order })}
            onCancel={onCancel}
          />
        ) : c.action === 'RULE_SOURCES' ? (
          <RuleSourcesCard
            c={c}
            editable={(pending || state === 'FAILED') && !readOnly}
            retry={state === 'FAILED'}
            results={results}
            onConfirm={(sources) => onConfirm({ sources })}
            onCancel={onCancel}
          />
        ) : c.action === 'RULE_KB' ? (
          <RuleKbCard
            c={c}
            editable={(pending || state === 'FAILED') && !readOnly}
            retry={state === 'FAILED'}
            onConfirm={(build) => onConfirm({ build })}
            onCancel={onCancel}
          />
        ) : (
          <CardBody c={c} />
        )}
        {note && <span className='wb-sm'>{note}</span>}
        {error && <span className='wb-sm down'>{error}</span>}
        {state === 'STALE' && <span className='wb-sm down'>{t('设置在卡片生成后被改过，请重新问一次生成新卡片')}</span>}
      </div>
      {pending && !readOnly && !OWN_BUTTONS.has(c.action) && (
        <div className='wb-cft'>
          <span className='wb-sp' />
          <button className='wb-btn' onClick={onCancel}>
            {t('取消')}
          </button>
          <button className='wb-btn pri' onClick={() => onConfirm()}>
            {t('确认')}
          </button>
        </div>
      )}
    </div>
  )
}

export function LinkView({ entry }: { entry: Entry }) {
  const { t } = useT()
  const d = ((entry.data.card as { data?: Num } | undefined)?.data ?? {}) as Num
  return (
    <a className='wb-chip' href={String(d.path)} target='_blank' rel='noreferrer'>
      <span className='wb-ic2 brand'>
        <Icon name='link' size={16} />
      </span>
      <span>
        <span className='wb-b'>{t('到后台页面操作')}</span> · {t(String(d.label ?? ''))}
        {d.why ? <span className='wb-muted'> · {String(d.why)}</span> : null}
      </span>
      <span className='wb-sp' />
      <Icon name='chev' />
    </a>
  )
}

export function Chip({ icon, tone, title, note, tag, on, onClick }: { icon: keyof typeof ICON; tone: string; title: ReactNode; note?: ReactNode; tag?: ReactNode; on?: boolean; onClick: () => void }) {
  return (
    <button className={`wb-chip${on ? ' on' : ''}`} onClick={onClick}>
      <span className={`wb-ic2 ${tone}`}>
        <Icon name={icon} size={16} />
      </span>
      <span>{title}</span>
      <span className='wb-sp' />
      {note && <span className='wb-xs wb-ph'>{note}</span>}
      {tag}
      <Icon name='chev' />
    </button>
  )
}
