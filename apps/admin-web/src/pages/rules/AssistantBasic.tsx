import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Checkbox, Divider, Input, InputNumber, Space, Switch, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'
import { N_, useT } from '../../i18n'
import { Row } from './Row'

type Settings = Required<Schemas['BasicSettings']>
type Topic = Settings['topics'][number]
type PriceField = Settings['price_fields'][number]

const SHORTCUTS_MAX = 3
const NOTE_MAX = 60
const TOPICS: [Topic, string][] = [
  ['GAMES', N_('选桌游')],
  ['TABLES', N_('空桌')],
  ['PRICES', N_('价格')],
  ['HOURS', N_('营业时间')]
]
const PRICE_FIELDS: [PriceField, string][] = [
  ['HOURLY', N_('单价')],
  ['CAP', N_('封顶')],
  ['START', N_('起步时长')],
  ['OVERTIME', N_('加班费')]
]

/** 基础查询设置（S26 §3a，配置 rul.basic） */
export function BasicRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['rul-basic'], queryFn: () => unwrap(api.GET('/api/v1/rul/basic/settings')) })
  const [form, setForm] = useState<Settings>()
  useEffect(() => {
    if (data) setForm(data as Settings)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/rul/basic/settings', { body: form! })), [['rul-basic']], t('已保存'))
  if (!form) return null

  /** 按固定顺序保存，顾客端就按这个顺序显示 */
  const pick = <T,>(all: [T, string][], chosen: unknown[]) => all.map(([k]) => k).filter((k) => chosen.includes(k))
  const setTopics = (v: unknown[]) => {
    const topics = pick(TOPICS, v)
    setForm({ ...form, topics, shortcuts: form.shortcuts.filter((x) => topics.includes(x)) })
  }
  const num = (key: 'pick_count' | 'beginner_max' | 'per_user_minute' | 'per_network_minute', min: number, max: number, suffix: string) => (
    <InputNumber style={{ width: 200 }} min={min} max={max} suffix={suffix} value={form[key]} onChange={(v) => setForm({ ...form, [key]: Number(v) })} />
  )
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Text theme='secondary'>{t('没有入桌的顾客也能使用。由程序查询店内数据，不产生模型费用。')}</Typography.Text>
      <Row label={t('可查询的内容')} help={t('取消勾选后，首页和对话页都不再出现')}>
        <Checkbox.Group value={form.topics} options={TOPICS.map(([value, label]) => ({ value, label: t(label) }))} onChange={setTopics} />
      </Row>
      <Row label={t('首页快捷项')} help={t('最多选 {{n}} 项', { n: SHORTCUTS_MAX })}>
        <Checkbox.Group
          value={form.shortcuts}
          options={TOPICS.map(([value, label]) => ({
            value,
            label: t(label),
            disabled: !form.topics.includes(value) || (form.shortcuts.length >= SHORTCUTS_MAX && !form.shortcuts.includes(value))
          }))}
          onChange={(v) => setForm({ ...form, shortcuts: pick(TOPICS, v) })}
        />
      </Row>
      <Divider />
      <Typography.Text strong>{t('选桌游')}</Typography.Text>
      <Row label={t('一次推荐')}>{num('pick_count', 1, 5, t('款'))}</Row>
      <Row label={t('只推荐在架的')} help={t('关闭时，在架的排在前面')}>
        <Switch value={form.on_shelf_only} onChange={(v) => setForm({ ...form, on_shelf_only: Boolean(v) })} />
      </Row>
      <Row label={t('适合新手')} help={t('难度不高于这一级的，算作适合新手')}>
        {num('beginner_max', 1, 5, t('级以内'))}
      </Row>
      <Divider />
      <Typography.Text strong>{t('价格')}</Typography.Text>
      <Row label={t('显示内容')} help={t('金额取自当前生效的价格版本，在“价格版本”中修改')}>
        <Checkbox.Group
          value={form.price_fields}
          // 单价是价格查询的主体，不能去掉；不想公开价格就关闭"价格"
          options={PRICE_FIELDS.map(([value, label]) => ({ value, label: t(label), disabled: value === 'HOURLY' }))}
          onChange={(v) => setForm({ ...form, price_fields: pick(PRICE_FIELDS, v) })}
        />
      </Row>
      <Row label={t('补充说明')}>
        <Input style={{ width: 420, maxWidth: '100%' }} maxlength={NOTE_MAX} showLimitNumber value={form.price_note} onChange={(v) => setForm({ ...form, price_note: String(v) })} />
      </Row>
      <Divider />
      <Typography.Text strong>{t('查询频率')}</Typography.Text>
      <Row label={t('每人每分钟最多')}>{num('per_user_minute', 1, 100, t('次'))}</Row>
      <Row label={t('同一网络每分钟最多')} help={t('店内顾客共用 Wi-Fi，不宜设得过低')}>
        {num('per_network_minute', 10, 5000, t('次'))}
      </Row>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存基础查询设置')}
      </Button>
    </Space>
  )
}
