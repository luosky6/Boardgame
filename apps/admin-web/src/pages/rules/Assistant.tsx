import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Alert, Button, Input, InputNumber, Space, Switch, Tabs, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuanToFen } from '../../money'
import { useWrite } from '../common'
import { N_, useT } from '../../i18n'
import { BasicRules } from './AssistantBasic'
import { Row } from './Row'

type Settings = Schemas['RulSettings']
type NumKey = 'per_user_10min' | 'per_table_day' | 'question_max_chars' | 'retention_days'
type PriceKey = 'price_in' | 'price_cached' | 'price_out'

const NAME_MAX = 12
/** 后端按微元记模型费用：1 分 = 10000 微元 */
const MICRO_PER_FEN = 10_000
/** 单价存「微元 / 千 token」，页面按平台公布的「元 / 百万 token」显示，差 1000 倍 */
const PRICE_SCALE = 1000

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

/** M-06 桌游助手：规则问答（S24a）和基础查询（S26）各一页 */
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
    </Tabs>
  )
}

/** 规则问答设置（S24a，配置 rul.settings）：名字、开关、次数和费用上限。知识库导入和发布用命令行。 */
function AnswerRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['rul-settings'], queryFn: () => unwrap(api.GET('/api/v1/rul/settings')) })
  const { data: status } = useQuery({ queryKey: ['rul-status'], queryFn: () => unwrap(api.GET('/api/v1/rul/status')) })
  const [form, setForm] = useState<Settings>()
  const [budget, setBudget] = useState('')
  useEffect(() => {
    if (!data) return
    setForm(data)
    setBudget(fenToYuan(Math.floor((data.daily_budget_micro ?? 0) / MICRO_PER_FEN)))
  }, [data])

  const save = useWrite(
    async () => {
      const fen = yuanToFen(budget)
      if (fen === null) throw new Error(t('费用上限格式不对'))
      const name = (form!.assistant_name ?? '').trim()
      if (!name) throw new Error(t('请填写助手名字'))
      return unwrap(api.PUT('/api/v1/rul/settings', { body: { ...form!, assistant_name: name, daily_budget_micro: fen * MICRO_PER_FEN } }))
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
      <Row
        label={t('每天模型费用上限')}
        help={
          <>
            {t('用完后当天不再回答，提示找店员')}
            {status && ` · ${t('今天已用 {{amount}} 元', { amount: (status.spent_micro_today / 1_000_000).toFixed(4) })}`}
          </>
        }
      >
        <Input style={{ width: 200 }} suffix={t('元')} value={budget} onChange={(v) => setBudget(String(v))} />
      </Row>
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
      <Typography.Text theme='secondary'>{t('单价只用来估算费用，请按模型平台公布的价格填写；分时段计价的填高峰价。')}</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存桌游助手设置')}
      </Button>
    </Space>
  )
}
