import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Input, InputNumber, Space, Switch, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuanToFen } from '../../money'
import { useWrite } from '../common'

type Settings = Schemas['RsvSettings']
type NumKey = Exclude<keyof Settings, 'schema_version' | 'deposit_fen' | 'waitlist_enabled'>

const FIELDS: { key: NumKey; label: string; suffix: string; min: number; max: number; help?: string }[] = [
  { key: 'max_days_ahead', label: '最多提前', suffix: '天', min: 0, max: 90 },
  { key: 'min_minutes', label: '最短时长', suffix: '分钟', min: 15, max: 1440 },
  { key: 'max_minutes', label: '最长时长', suffix: '分钟', min: 15, max: 1440 },
  { key: 'default_minutes', label: '默认时长', suffix: '分钟', min: 15, max: 1440 },
  { key: 'max_party_size', label: '人数上限', suffix: '人', min: 1, max: 100 },
  { key: 'max_active_per_user', label: '每位顾客同时有效的预约', suffix: '条', min: 1, max: 20 },
  { key: 'hold_before_minutes', label: '开始前多久显示"已预定"', suffix: '分钟', min: 0, max: 720, help: '指定了桌位的预约，在这个时间之后桌况上显示已预定，给别的客人登记要二次确认' },
  { key: 'no_show_minutes', label: '超过开始时间多久算爽约', suffix: '分钟', min: 5, max: 720, help: '爽约后释放预留，押金不退' },
  { key: 'deposit_refund_hours', label: '开始前多少小时以前取消全额退押金', suffix: '小时', min: 0, max: 168 },
  { key: 'party_max_size', label: '拼团最多人数上限', suffix: '人', min: 2, max: 50 },
  { key: 'party_max_active_per_user', label: '每位顾客同时发起的拼团', suffix: '个', min: 1, max: 20 },
  { key: 'party_deadline_minutes', label: '拼团开始前多久截止加入', suffix: '分钟', min: 0, max: 1440, help: '截止时人数不足最少人数自动取消，并通知成员' },
  { key: 'waitlist_call_minutes', label: '等位叫号后多久内到前台', suffix: '分钟', min: 1, max: 120, help: '超时自动过号，并通知顾客' }
]

/** 预约、拼团与等位设置（S7a spec §4.6、S7b spec §4.8、S12a spec §4.6，配置 rsv.settings）。押金为 0 表示不收。 */
export function ReservationRules() {
  const { data } = useQuery({ queryKey: ['rsv-settings'], queryFn: () => unwrap(api.GET('/api/v1/rsv/settings')) })
  const [form, setForm] = useState<Settings>()
  const [deposit, setDeposit] = useState('0.00')
  useEffect(() => {
    if (data) {
      setForm(data)
      setDeposit(fenToYuan(data.deposit_fen ?? 0))
    }
  }, [data])

  const save = useWrite(
    async () => {
      const fen = yuanToFen(deposit)
      if (fen === null) throw new Error('押金格式不对')
      return unwrap(api.PUT('/api/v1/rsv/settings', { body: { ...form!, deposit_fen: fen } }))
    },
    [['rsv-settings']],
    '已保存'
  )

  if (!form) return null
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      {FIELDS.map((f) => (
        <Space key={f.key} align='center'>
          <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>{f.label}：</span>
          <InputNumber style={{ width: 180 }} min={f.min} max={f.max} suffix={f.suffix} value={form[f.key]} onChange={(v) => setForm({ ...form, [f.key]: Number(v) })} />
          {f.help && <Typography.Text theme='secondary'>{f.help}</Typography.Text>}
        </Space>
      ))}
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>预约押金：</span>
        <Input style={{ width: 180 }} suffix='元' value={deposit} onChange={(v) => setDeposit(String(v))} />
        <Typography.Text theme='secondary'>0 表示不收；收押金时顾客预约后先付押金才确认，到店后原路退回</Typography.Text>
      </Space>
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>开放顾客线上取号：</span>
        <Switch value={form.waitlist_enabled ?? true} onChange={(v) => setForm({ ...form, waitlist_enabled: Boolean(v) })} />
        <Typography.Text theme='secondary'>关闭后顾客首页不显示等位，店员仍可代客取号</Typography.Text>
      </Space>
      <Typography.Text theme='secondary'>店员代建的预约（电话预定）不收押金；店员取消一律全额退还。</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        保存预约、拼团与等位设置
      </Button>
    </Space>
  )
}
