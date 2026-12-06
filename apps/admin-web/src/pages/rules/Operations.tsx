import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, InputNumber, Space, TagInput, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'

type Settings = Schemas['OpsSettings']
type TicketType = keyof NonNullable<Settings['ticket_priority']>

const TYPES: { key: TicketType; label: string }[] = [
  { key: 'CALL', label: '呼叫店员' },
  { key: 'CHECKOUT_HELP', label: '结账协助' },
  { key: 'ORDER', label: '点单' },
  { key: 'TEACH', label: '教学' },
  { key: 'RULES', label: '规则讲解' },
  { key: 'CLEAN', label: '清理' },
  { key: 'RESHELVE', label: '归位' },
  { key: 'REPAIR', label: '维修' },
  { key: 'OTHER', label: '其他' }
]

/** 门店运营设置（S8a spec §7，配置 ops.settings）：工单类型优先级、超时未结账异常的时长；S8b 流失原因选项。 */
export function OperationRules() {
  const { data } = useQuery({ queryKey: ['ops-settings'], queryFn: () => unwrap(api.GET('/api/v1/ops/settings')) })
  const [form, setForm] = useState<Settings>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])

  const save = useWrite(() => unwrap(api.PUT('/api/v1/ops/settings', { body: form! })), [['ops-settings']], '已保存')

  if (!form) return null
  const pr = form.ticket_priority ?? {}
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Text theme='secondary'>待领取工单先按优先级（1 最先）排，同优先级先到先得。</Typography.Text>
      {TYPES.map((t) => (
        <Space key={t.key} align='center'>
          <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>{t.label}：</span>
          <InputNumber
            style={{ width: 180 }}
            min={1}
            max={9}
            value={pr[t.key] ?? 5}
            onChange={(v) => setForm({ ...form, ticket_priority: { ...pr, [t.key]: Number(v) } })}
          />
        </Space>
      ))}
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>计时超过多久算超时未结账：</span>
        <InputNumber
          style={{ width: 180 }}
          min={0}
          max={48}
          suffix='小时'
          value={form.overtime_hours}
          onChange={(v) => setForm({ ...form, overtime_hours: Number(v) })}
        />
        <Typography.Text theme='secondary'>0 表示只在打烊时检查还在计时的玩家</Typography.Text>
      </Space>
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>流失原因选项：</span>
        <TagInput
          style={{ width: 520 }}
          value={form.churn_reasons ?? []}
          max={20}
          placeholder='输入后回车添加，每项最多 20 字'
          onChange={(v) => setForm({ ...form, churn_reasons: v.map((x) => String(x).trim().slice(0, 20)).filter(Boolean) })}
        />
      </Space>
      <Typography.Text theme='secondary'>店员在小程序「快速登记」登记流失原因时从这些选项里选；改动不影响已登记的记录。</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        保存运营设置
      </Button>
    </Space>
  )
}
