import { dictLabel } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Alert, Button, Checkbox, DatePicker, Input, InputNumber, Space, Switch, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuanToFen } from '../../money'
import { fmtTime, useWrite } from '../common'
import { N_, useT } from '../../i18n'
import { Row } from './Row'

type Settings = Schemas['AgtSettings']
type Tool = NonNullable<Settings['disabled_tools']>[number]
type Run = Schemas['RunRow']
type MoneyKey = 'customer_daily_micro' | 'staff_daily_micro' | 'store_daily_micro' | 'customer_turn_micro' | 'staff_turn_micro' | 'manager_turn_micro'

/** 后端按微元记模型费用：1 分 = 10000 微元 */
const MICRO_PER_FEN = 10_000
const microText = (micro: number) => (micro / 1_000_000).toFixed(4)

const MONEY: { key: MoneyKey; label: string; help?: string }[] = [
  { key: 'customer_daily_micro', label: N_('每位顾客每天'), help: N_('用完后当天只能用基础查询') },
  { key: 'staff_daily_micro', label: N_('每位店员每天') },
  { key: 'store_daily_micro', label: N_('全店每天'), help: N_('含规则问答，不含店长') },
  { key: 'customer_turn_micro', label: N_('顾客每个问题') },
  { key: 'staff_turn_micro', label: N_('店员每个问题') },
  { key: 'manager_turn_micro', label: N_('店长每个问题'), help: N_('店长没有每天上限，只有这一项') }
]

/** 工具名对应的说明；顺序即页面上的顺序 */
const TOOLS: [Tool, string][] = [
  ['pick_games', N_('推荐桌游')],
  ['free_tables', N_('空桌')],
  ['opening_hours', N_('营业时间')],
  ['prices', N_('价格')],
  ['game_info', N_('桌游详情')],
  ['rules_answer', N_('规则问答')],
  ['my_play', N_('我的计时和消费')],
  ['my_reservations', N_('我的预约和拼团')],
  ['my_points', N_('我的积分')],
  ['table_board', N_('桌况（店员）')],
  ['game_whereabouts', N_('桌游位置（店员）')],
  ['open_tickets', N_('待领取工单（店员）')],
  ['to_reshelve', N_('待归位（店员）')],
  // S27b 待确认卡片：只出卡片，用户点确认后走原接口
  ['propose_call_staff', N_('卡片：叫店员（在桌顾客）')],
  ['propose_wish', N_('卡片：加入想玩（在桌顾客）')],
  ['propose_reserve', N_('卡片：去预约（顾客）')],
  ['propose_open_game', N_('卡片：看桌游详情（顾客）')],
  ['propose_claim_ticket', N_('卡片：领取工单（店员）')],
  ['propose_reshelve', N_('卡片：登记归位（店员）')],
  // S27c 经营分析：需要 dat.report.view（与后台报表同一权限）
  ['analyze_overview', N_('分析：店铺状况')],
  ['analyze_ops', N_('分析：运营报表')],
  ['analyze_channels', N_('分析：渠道报表')],
  ['analyze_forecast', N_('分析：经营预测')],
  ['analyze_payback', N_('分析：桌游回本')],
  ['analyze_purchase', N_('分析：采购建议')],
  // S27d 店长工作台：只在电脑后台的工作台里提供
  ['read_config', N_('工作台：读设置')],
  ['propose_config', N_('工作台：改设置卡片')],
  ['read_pricing', N_('工作台：读价格版本')],
  ['propose_pricing_draft', N_('工作台：价格草稿卡片')],
  ['list_reservations', N_('工作台：查预约')],
  ['list_exceptions', N_('工作台：查异常')],
  ['audit_log', N_('工作台：查审计记录')],
  ['propose_assign_ticket', N_('工作台：指派工单卡片')],
  ['propose_complete_ticket', N_('工作台：完成工单卡片')],
  ['propose_dismiss_exception', N_('工作台：关闭异常卡片')],
  ['open_page', N_('工作台：后台页面入口')],
  ['list_files', N_('工作台：查上传的文件')],
  ['start_job', N_('工作台：后台任务')],
  ['read_file', N_('工作台：读表格')],
  ['propose_purchase', N_('工作台：采购入库卡片')],
  ['search_rules', N_('工作台：搜规则网页')],
  ['read_rule_page', N_('工作台：读规则网页')],
  ['propose_rule_sources', N_('工作台：规则来源卡片')],
  ['list_rule_sources', N_('工作台：查已保存的规则来源')],
  ['propose_rule_kb', N_('工作台：规则书建库卡片')]
]
const TOOL_NAME = Object.fromEntries(TOOLS) as Record<string, string>

const ROUTE: Record<string, string> = { BASIC: N_('基础查询'), RULE: N_('规则问答'), AGENT: N_('门店助手'), LIMIT: N_('额度用完') }
const STOP: Record<string, string> = {
  STEPS: N_('步数上限'),
  TIME: N_('时间上限'),
  BUDGET: N_('费用上限'),
  LENGTH: N_('回答太长'),
  ERROR: N_('模型出错'),
  INTERNAL: N_('程序出错'),
  CANCELLED: N_('连接断开'),
  INTERRUPTED: N_('中断'),
  USER: N_('用户停止')
}

/** 门店助手设置（S27a，配置 agt.settings）：费用上限、每个问题的步数和时间、工具开关 */
export function AgentRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['agt-settings'], queryFn: () => unwrap(api.GET('/api/v1/agt/settings')) })
  const [form, setForm] = useState<Settings>()
  const [money, setMoney] = useState<Record<MoneyKey, string>>()
  useEffect(() => {
    if (!data) return
    setForm(data)
    setMoney(Object.fromEntries(MONEY.map((m) => [m.key, fenToYuan(Math.floor(data[m.key] / MICRO_PER_FEN))])) as Record<MoneyKey, string>)
  }, [data])

  const save = useWrite(
    async () => {
      const body = { ...form! }
      for (const m of MONEY) {
        const fen = yuanToFen(money![m.key])
        if (fen === null) throw new Error(t('费用上限格式不对'))
        body[m.key] = fen * MICRO_PER_FEN
      }
      return unwrap(api.PUT('/api/v1/agt/settings', { body }))
    },
    [['agt-settings'], ['agt-runs']],
    t('已保存')
  )

  if (!form || !money) return null
  const disabled = form.disabled_tools ?? []
  const off = new Set(disabled)
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Alert theme='info' message={t('门店助手用规则问答的开关和名字；规则问答关闭时，只剩基础查询。')} />
      <Row label={t('未入桌顾客可以自由提问')} help={t('只对已登录的顾客；没登录的访客始终只能用基础查询')}>
        <Switch value={form.visitor_free_form} onChange={(v) => setForm({ ...form, visitor_free_form: Boolean(v) })} />
      </Row>
      {MONEY.map((m) => (
        <Row key={m.key} label={t(m.label)} help={m.help && t(m.help)}>
          <Input style={{ width: 200 }} suffix={t('元')} value={money[m.key]} onChange={(v) => setMoney({ ...money, [m.key]: String(v) })} />
        </Row>
      ))}
      <Row label={t('每个问题最多')} help={t('调用一次模型算一步')}>
        <InputNumber style={{ width: 200 }} min={1} max={20} suffix={t('步')} value={form.turn_steps} onChange={(v) => setForm({ ...form, turn_steps: Number(v) })} />
      </Row>
      <Row label={t('每个问题最长')}>
        <InputNumber style={{ width: 200 }} min={10} max={80} suffix={t('秒')} value={form.turn_seconds} onChange={(v) => setForm({ ...form, turn_seconds: Number(v) })} />
      </Row>
      <Row label={t('带上最近几轮对话')} help={t('只带问题和文字回答')}>
        <InputNumber style={{ width: 200 }} min={0} max={5} suffix={t('轮')} value={form.history_turns} onChange={(v) => setForm({ ...form, history_turns: Number(v) })} />
      </Row>
      <Row label={t('待确认卡片有效时间')} help={t('过期后点确认不会执行，需要重新问')}>
        <InputNumber style={{ width: 200 }} min={1} max={60} suffix={t('分钟')} value={form.card_minutes} onChange={(v) => setForm({ ...form, card_minutes: Number(v) })} />
      </Row>
      <Row label={t('每个问题最多出几张卡片')}>
        <InputNumber style={{ width: 200 }} min={1} max={10} suffix={t('张')} value={form.turn_cards} onChange={(v) => setForm({ ...form, turn_cards: Number(v) })} />
      </Row>
      <Row label={t('可以使用的工具')} help={t('关闭后助手看不到这个工具，也不能调用')}>
        <Space breakLine>
          {TOOLS.map(([name, label]) => (
            <Checkbox
              key={name}
              checked={!off.has(name)}
              onChange={(on) => setForm({ ...form, disabled_tools: on ? disabled.filter((x) => x !== name) : [...disabled, name] })}
            >
              {t(label)}
            </Checkbox>
          ))}
        </Space>
      </Row>
      <Typography.Text theme='secondary'>{t('规则问答的费用也计入这里的上限；用完后提示找店员，基础查询不受影响。')}</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存门店助手设置')}
      </Button>
    </Space>
  )
}

/** 运行记录（S27a AC-11）：每个问题走了哪条路、用了哪些工具、花了多少；没有提问原文和使用者 */
export function AgentRuns() {
  const { t } = useT()
  const [day, setDay] = useState<string>()
  const { data, isPending } = useQuery({
    queryKey: ['agt-runs', day],
    queryFn: () => unwrap(api.GET('/api/v1/agt/runs', { params: { query: day ? { day } : {} } }))
  })
  const total = (data?.costs ?? []).reduce((s, c) => s + c.settled_micro, 0)
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <DatePicker value={day ?? data?.day} onChange={(v) => setDay(String(v))} />
        <Typography.Text>
          {t('当天模型费用 {{amount}} 元', { amount: microText(total) })}
          {(data?.costs ?? []).map((c) => ` · ${dictLabel('agt.subject_kind', c.subject_kind)} ${microText(c.settled_micro)}`)}
        </Typography.Text>
      </Space>
      <Table
        rowKey='started_at'
        loading={isPending}
        data={data?.rows ?? []}
        columns={[
          { colKey: 'started_at', title: t('时间'), width: 180, cell: ({ row }: { row: Run }) => fmtTime(row.started_at) },
          { colKey: 'subject_kind', title: t('提问的人'), cell: ({ row }: { row: Run }) => dictLabel('agt.subject_kind', row.subject_kind) },
          { colKey: 'route', title: t('处理方式'), cell: ({ row }: { row: Run }) => t(ROUTE[row.route] ?? row.route) },
          { colKey: 'tools', title: t('用到的工具'), cell: ({ row }: { row: Run }) => row.tools.map((x) => t(TOOL_NAME[x] ?? x)).join(t('、')) || '—' },
          { colKey: 'steps', title: t('步数'), width: 80 },
          { colKey: 'denied', title: t('被拒绝'), width: 90 },
          {
            colKey: 'cards',
            title: t('卡片（确认 / 成功）'),
            width: 140,
            cell: ({ row }: { row: Run }) => (row.cards ? `${row.cards}（${row.confirmed ?? 0} / ${row.executed ?? 0}）` : '—')
          },
          {
            colKey: 'stop_reason',
            title: t('结束原因'),
            cell: ({ row }: { row: Run }) => (row.stop_reason ? (STOP[row.stop_reason] ? t(STOP[row.stop_reason]) : `${t('没有问成')} (${row.stop_reason})`) : row.status === 'RUNNING' ? t('进行中') : t('正常'))
          },
          { colKey: 'cost_micro', title: t('费用（元）'), width: 110, cell: ({ row }: { row: Run }) => microText(row.cost_micro) },
          { colKey: 'duration_ms', title: t('用时（秒）'), width: 110, cell: ({ row }: { row: Run }) => (row.duration_ms === null ? '—' : (row.duration_ms / 1000).toFixed(1)) }
        ]}
      />
    </Space>
  )
}
