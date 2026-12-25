import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Alert, Button, Input, InputNumber, Space, Switch, Table, Tabs, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'
import { N_, useT } from '../../i18n'
import { AgentRules, AgentRuns } from './AssistantAgent'
import { BasicRules } from './AssistantBasic'
import { Row } from './Row'
import { RuleLibrary } from './RuleLibrary'
import { RuleSources } from './RuleSources'

type Settings = Schemas['RulSettings']
type NumKey = 'per_user_10min' | 'per_table_day' | 'question_max_chars' | 'retention_days'
type Day = Schemas['RulDay']
type PriceKey = 'price_in' | 'price_cached' | 'price_out'

const NAME_MAX = 12
/** 单价存「微元 / 千 token」，页面按平台公布的「元 / 百万 token」显示，差 1000 倍 */
const PRICE_SCALE = 1000
const MICRO = 1_000_000

const FIELDS: { key: NumKey; label: string; suffix: string; min: number; max: number; help?: string }[] = [
  { key: 'per_user_10min', label: N_('每人每 10 分钟最多问'), suffix: N_('次'), min: 1, max: 200, help: N_('顾客和店员都按这个数限制') },
  { key: 'per_table_day', label: N_('每桌每天最多问'), suffix: N_('次'), min: 1, max: 2000, help: N_('只算顾客的提问') },
  { key: 'question_max_chars', label: N_('每个问题最多'), suffix: N_('字'), min: 20, max: 500 },
  { key: 'retention_days', label: N_('问答记录保留'), suffix: N_('天'), min: 1, max: 730, help: N_('到期自动删除') }
]
const PRICES: { key: PriceKey; label: string }[] = [
  { key: 'price_in', label: N_('输入单价') },
  { key: 'price_cached', label: N_('缓存命中的输入单价') },
  { key: 'price_out', label: N_('输出单价') }
]

/** M-06 桌游助手：规则问答（S24a）、基础查询（S26）、门店助手和运行记录（S27a）各一页 */
export function AssistantRules() {
  const { t } = useT()
  return (
    <Tabs defaultValue='rules'>
      <Tabs.TabPanel value='rules' label={t('规则问答')}>
        <AnswerRules />
      </Tabs.TabPanel>
      <Tabs.TabPanel value='basic' label={t('基础查询')} destroyOnHide={false}>
        <BasicRules />
      </Tabs.TabPanel>
      <Tabs.TabPanel value='agent' label={t('门店助手')} destroyOnHide={false}>
        <AgentRules />
      </Tabs.TabPanel>
      <Tabs.TabPanel value='library' label={t('规则库')}>
        <RuleLibrary />
      </Tabs.TabPanel>
      <Tabs.TabPanel value='sources' label={t('规则来源')}>
        <RuleSources />
      </Tabs.TabPanel>
      <Tabs.TabPanel value='runs' label={t('运行记录')}>
        <AgentRuns />
      </Tabs.TabPanel>
    </Tabs>
  )
}

/** 规则问答设置（S24a，配置 rul.settings）：名字、开关、次数和费用上限。知识库在「规则库」页核对和发布（S24c）。 */
function AnswerRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['rul-settings'], queryFn: () => unwrap(api.GET('/api/v1/rul/settings')) })
  const { data: status } = useQuery({ queryKey: ['rul-status'], queryFn: () => unwrap(api.GET('/api/v1/rul/status')) })
  const [form, setForm] = useState<Settings>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])

  const save = useWrite(
    async () => {
      const name = (form!.assistant_name ?? '').trim()
      if (!name) throw new Error(t('请填写助手名字'))
      return unwrap(api.PUT('/api/v1/rul/settings', { body: { ...form!, assistant_name: name } }))
    },
    [['rul-settings'], ['rul-status']],
    t('已保存')
  )

  if (!form) return null
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      {status && status.published === 0 && <Alert theme='warning' message={t('还没有发布任何桌游的规则资料，开启后顾客和店员也看不到入口。')} />}
      {status?.llm === 'mock' && <Alert theme='info' message={t('现在用的是模拟模型，回答不是真实的规则内容。')} />}
      <Row label={t('启用')}>
        <Switch value={form.enabled} onChange={(v) => setForm({ ...form, enabled: Boolean(v) })} />
      </Row>
      <Row label={t('助手名字')} help={t('显示在顾客端和店员端，最多 {{n}} 个字；自己起的名字不翻译', { n: NAME_MAX })}>
        <Input style={{ width: 200 }} maxlength={NAME_MAX} value={form.assistant_name} onChange={(v) => setForm({ ...form, assistant_name: String(v) })} />
      </Row>
      {FIELDS.map((f) => (
        <Row key={f.key} label={t(f.label)} help={f.help && t(f.help)}>
          <InputNumber style={{ width: 200 }} min={f.min} max={f.max} suffix={t(f.suffix)} value={form[f.key]} onChange={(v) => setForm({ ...form, [f.key]: Number(v) })} />
        </Row>
      ))}
      <Row label={t('每天模型费用')} help={t('上限在「门店助手」页设置，规则问答和门店助手合计')}>
        <Typography.Text>{status ? t('今天已用 {{amount}} 元', { amount: (status.spent_micro_today / 1_000_000).toFixed(4) }) : '—'}</Typography.Text>
      </Row>
      <Row label={t('每次建库最多花')} help={t('含起草、核对、测试和文字识别；到了就停，可以调高后重试')}>
        <InputNumber
          style={{ width: 200 }}
          min={0.1}
          max={100}
          decimalPlaces={2}
          suffix={t('元')}
          value={(form.build_max_micro ?? 0) / MICRO}
          onChange={(v) => setForm({ ...form, build_max_micro: Math.round(Number(v) * MICRO) })}
        />
      </Row>
      <Row label={t('建库时要核对的图片')} help={t('有文字的页里，占整页这个范围的图片会列出来核对。下限调低会多出图标和插图，上限调高会多出整页底图；只影响之后的建库')}>
        <Space align='center' size='small'>
          <InputNumber
            style={{ width: 84 }}
            theme='normal'
            min={1}
            max={(form.picture_max_percent ?? 90) - 1}
            suffix='%'
            value={form.picture_min_percent}
            onChange={(v) => setForm({ ...form, picture_min_percent: Number(v) })}
          />
          <span>~</span>
          <InputNumber
            style={{ width: 84 }}
            theme='normal'
            min={(form.picture_min_percent ?? 10) + 1}
            max={100}
            suffix='%'
            value={form.picture_max_percent}
            onChange={(v) => setForm({ ...form, picture_max_percent: Number(v) })}
          />
        </Space>
      </Row>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存桌游助手设置')}
      </Button>
      {status && <AnswerStats days={status.days} />}
      <PriceRules />
    </Space>
  )
}

/** 最近 7 个营业日的规则问答次数和费用（S29），不显示任何问题 */
function AnswerStats({ days }: { days: Day[] }) {
  const { t } = useT()
  const col = (colKey: string, title: string, cell: (d: Day) => string | number) => ({ colKey, title, width: 100, cell: ({ row }: { row: Day }) => cell(row) })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Title level='h6'>{t('最近 7 天的规则问答')}</Typography.Title>
      <Typography.Text theme='secondary'>
        {t('引文对不上或格式不对的回答会核对第二遍；两次结论不一致时只显示依据，请店员确认。费用不含建库和测试。')}
      </Typography.Text>
      <Table
        rowKey='day'
        data={days}
        empty={t('还没有人提问')}
        columns={[
          col('day', t('营业日'), (d) => d.day.slice(5)),
          col('asked', t('提问'), (d) => d.asked),
          col('reviewed', t('核对第二遍'), (d) => d.reviewed),
          col('differed', t('两次不一致'), (d) => d.differed),
          col('cost', t('费用（元）'), (d) => (d.cost_micro / MICRO).toFixed(4)),
          col('cache', t('缓存命中率'), (d) => (d.tokens_in ? `${Math.round((d.tokens_cached / d.tokens_in) * 100)}%` : '—')),
          col('reused', t('复用回答'), (d) => d.reused),
          col('review_failed', t('没有核对成'), (d) => d.review_failed),
          col('failed', t('提问出错'), (d) => d.failed)
        ]}
      />
    </Space>
  )
}

/** 模型单价（S28d，配置 plt.llm_price）：规则问答和门店助手共用，只在这里改 */
function PriceRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['llm-price'], queryFn: () => unwrap(api.GET('/api/v1/plt/llm-price')) })
  const [form, setForm] = useState<Schemas['LlmPrice']>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/plt/llm-price', { body: { ...form!, peak_hours: form!.peak_hours?.filter(Boolean) } })), [['llm-price']], t('已保存'))
  if (!form) return null
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Title level='h6'>{t('模型单价')}</Typography.Title>
      <Typography.Text theme='secondary'>{t('规则问答和门店助手共用；改动只影响之后的费用估算。')}</Typography.Text>
      {PRICES.map((p) => (
        <Row key={p.key} label={t(p.label)}>
          <InputNumber
            style={{ width: 200 }}
            theme='normal'
            min={0}
            max={1000}
            decimalPlaces={3}
            suffix={t('元 / 百万 token')}
            value={(form[p.key] ?? 0) / PRICE_SCALE}
            onChange={(v) => setForm({ ...form, [p.key]: Math.round(Number(v) * PRICE_SCALE) })}
          />
        </Row>
      ))}
      <Row label={t('高峰时段')} help={t('周一到周五，如 09:00-12:00；多段用逗号隔开')}>
        <Input
          style={{ width: 320 }}
          value={(form.peak_hours ?? []).join(',')}
          onChange={(v) => setForm({ ...form, peak_hours: v.split(/[,，]/).map((x) => x.trim()) })}
        />
      </Row>
      <Row label={t('非高峰价')} help={t('占高峰价的百分比；不分时段计价的填 100')}>
        <InputNumber
          style={{ width: 200 }}
          theme='normal'
          min={0}
          max={100}
          decimalPlaces={0}
          suffix='%'
          value={form.off_peak_percent ?? 100}
          onChange={(v) => setForm({ ...form, off_peak_percent: Number(v) })}
        />
      </Row>
      <Row label={t('每次网页搜索或读取')} help={t('门店助手找规则时用')}>
        <InputNumber
          style={{ width: 200 }}
          theme='normal'
          min={0}
          max={1}
          decimalPlaces={4}
          suffix={t('元 / 次')}
          value={(form.price_web ?? 0) / MICRO}
          onChange={(v) => setForm({ ...form, price_web: Math.round(Number(v) * MICRO) })}
        />
      </Row>
      <Row label={t('文字识别每页')} help={t('规则书建库时识别没有文字的页，或店长点"识别"时用')}>
        <InputNumber
          style={{ width: 200 }}
          theme='normal'
          min={0}
          max={1}
          decimalPlaces={4}
          suffix={t('元 / 页')}
          value={(form.price_ocr ?? 0) / MICRO}
          onChange={(v) => setForm({ ...form, price_ocr: Math.round(Number(v) * MICRO) })}
        />
      </Row>
      <Typography.Text theme='secondary'>{t('单价只用来估算费用，请按模型平台公布的价格填写；分时段计价的填高峰价。')}</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存模型单价')}
      </Button>
    </Space>
  )
}
