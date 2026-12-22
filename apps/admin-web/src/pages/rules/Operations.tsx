import { dictLabel, dictOptions } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Checkbox, InputNumber, Space, TagInput, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'
import { useT } from '../../i18n'
import { Row } from './Row'

type Settings = Schemas['OpsSettings']
type TicketType = keyof NonNullable<Settings['ticket_priority']>

// 顺序即设置页的排列顺序
const TYPES: TicketType[] = ['CALL', 'CHECKOUT_HELP', 'ORDER', 'TEACH', 'RULES', 'CLEAN', 'RESHELVE', 'REPAIR', 'OTHER']

/** 门店运营设置（S8a spec §7，配置 ops.settings）：工单类型优先级、超时未结账异常的时长；S8b 流失原因选项。 */
export function OperationRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['ops-settings'], queryFn: () => unwrap(api.GET('/api/v1/ops/settings')) })
  const [form, setForm] = useState<Settings>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])

  const save = useWrite(() => unwrap(api.PUT('/api/v1/ops/settings', { body: form! })), [['ops-settings']], t('已保存'))

  if (!form) return null
  const pr = form.ticket_priority ?? {}
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Text theme='secondary'>{t('待领取工单先按优先级（1 最先）排，同优先级先到先得。')}</Typography.Text>
      {TYPES.map((tp) => (
        <Space key={tp} align='center'>
          <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>{dictLabel('ops.ticket_type', String(tp))}：</span>
          <InputNumber
            style={{ width: 180 }}
            min={1}
            max={9}
            value={pr[tp] ?? 5}
            onChange={(v) => setForm({ ...form, ticket_priority: { ...pr, [tp]: Number(v) } })}
          />
        </Space>
      ))}
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>{t('计时超过多久算超时未结账')}：</span>
        <InputNumber
          style={{ width: 180 }}
          min={0}
          max={48}
          suffix={t('小时')}
          value={form.overtime_hours}
          onChange={(v) => setForm({ ...form, overtime_hours: Number(v) })}
        />
        <Typography.Text theme='secondary'>{t('0 表示只在打烊时检查还在计时的玩家')}</Typography.Text>
      </Space>
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>{t('登记后可删除的时间')}：</span>
        <InputNumber
          style={{ width: 180 }}
          min={0}
          max={120}
          suffix={t('分钟')}
          value={form.registration_delete_minutes}
          onChange={(v) => setForm({ ...form, registration_delete_minutes: Number(v) })}
        />
        <Typography.Text theme='secondary'>{t('允许 0~120 分钟；0 表示登记后不能删除。只影响之后的删除操作')}</Typography.Text>
      </Space>
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>{t('工作记录最长日期范围')}：</span>
        <InputNumber
          style={{ width: 180 }}
          min={1}
          max={92}
          suffix={t('天')}
          value={form.work_report_max_days}
          onChange={(v) => setForm({ ...form, work_report_max_days: Number(v) })}
        />
        <Typography.Text theme='secondary'>{t('允许 1~92 天；员工工作量页和小程序「我的工作」按此限制')}</Typography.Text>
      </Space>
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>{t('流失原因选项')}：</span>
        <TagInput
          style={{ width: 520 }}
          value={form.churn_reasons ?? []}
          max={20}
          placeholder={t('输入后回车添加，每项最多 20 字')}
          onChange={(v) => setForm({ ...form, churn_reasons: v.map((x) => String(x).trim().slice(0, 20)).filter(Boolean) })}
        />
      </Space>
      <Typography.Text theme='secondary'>{t('店员在小程序「快速登记」登记流失原因时从这些选项里选；改动不影响已登记的记录。')}</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存运营设置')}
      </Button>
      <BotRules />
    </Space>
  )
}

/** 群机器人发送哪些工单和异常（S28d，配置 plt.notify）：只影响是否发到群，站内通知不变。 */
function BotRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['notify-rules'], queryFn: () => unwrap(api.GET('/api/v1/plt/notify-rules')) })
  const [form, setForm] = useState<Schemas['NotifyRules']>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/plt/notify-rules', { body: form! })), [['notify-rules']], t('已保存'))
  if (!form) return null
  // 归位工单只刷新列表，不提醒，所以不能选
  const ticketTypes = dictOptions('ops.ticket_type').filter((o) => o.value !== 'RESHELVE')
  const exceptionTypes = dictOptions('ops.exception_type')
  const all = exceptionTypes.map((o) => String(o.value))
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Title level='h6'>{t('发到群机器人')}</Typography.Title>
      <Typography.Text theme='secondary'>{t('只决定是否发到工作群；店员在小程序里收到的通知不变。')}</Typography.Text>
      <Row label={t('工单')}>
        <Checkbox.Group options={ticketTypes} value={form.ticket_types ?? []} onChange={(v) => setForm({ ...form, ticket_types: v.map(String) })} />
      </Row>
      <Row label={t('异常')} help={t('全选时，以后新增的异常类型也会发送')}>
        {/* 空值表示全部 */}
        <Checkbox.Group
          options={exceptionTypes}
          value={form.exception_types ?? all}
          onChange={(v) => setForm({ ...form, exception_types: all.every((x) => v.includes(x)) ? null : v.map(String) })}
        />
      </Row>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存群机器人设置')}
      </Button>
    </Space>
  )
}
