import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, InputNumber, Space, Switch, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'

type Settings = Schemas['InspectionSettings']
type NumKey = 'every_uses' | 'every_days' | 'max_open'

const NUMS: { key: NumKey; label: string; suffix: string; min: number; max: number; help: string }[] = [
  { key: 'every_uses', label: '每使用多少次检查', suffix: '次', min: 0, max: 1000, help: '自上次检查以来在桌登记的次数；0 表示不按次数' },
  { key: 'every_days', label: '每隔多少天检查', suffix: '天', min: 0, max: 730, help: '自上次检查（没检查过按入库）；0 表示不按天数' },
  { key: 'max_open', label: '同时最多未完成任务', suffix: '条', min: 1, max: 500, help: '达到后先不生成，避免一次压给店员太多' }
]

/** 配件检查设置（S13c spec §3.1，配置 gam.inspection）。每小时扫描在架的库存生成检查任务。 */
export function InspectionRules() {
  const { data } = useQuery({ queryKey: ['inspection-settings'], queryFn: () => unwrap(api.GET('/api/v1/gam/inspection-settings')) })
  const [form, setForm] = useState<Settings>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])

  const save = useWrite(() => unwrap(api.PUT('/api/v1/gam/inspection-settings', { body: form! })), [['inspection-settings']], '已保存')

  if (!form) return null
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 220, textAlign: 'right' }}>自动生成检查任务：</span>
        <Switch value={form.enabled ?? true} onChange={(v) => setForm({ ...form, enabled: Boolean(v) })} />
        <Typography.Text theme='secondary'>关闭后不再自动生成，已有任务保留；店员仍可在库存页手动发起</Typography.Text>
      </Space>
      {NUMS.map((f) => (
        <Space key={f.key} align='center'>
          <span style={{ display: 'inline-block', width: 220, textAlign: 'right' }}>{f.label}：</span>
          <InputNumber style={{ width: 160 }} min={f.min} max={f.max} suffix={f.suffix} value={form[f.key]} onChange={(v) => setForm({ ...form, [f.key]: Number(v) })} />
          <Typography.Text theme='secondary'>{f.help}</Typography.Text>
        </Space>
      ))}
      <Typography.Text theme='secondary'>店员在"配件检查"按配件清单清点；缺件或损坏会自动送修并开维修记录。</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        保存配件检查设置
      </Button>
    </Space>
  )
}
