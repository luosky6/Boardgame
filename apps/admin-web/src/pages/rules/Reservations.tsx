import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Input, InputNumber, Space, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuanToFen } from '../../money'
import { useWrite } from '../common'
import { N_, useT } from '../../i18n'

type Settings = Schemas['RsvSettings']
type NumKey = Exclude<keyof Settings, 'schema_version' | 'deposit_fen'>

const FIELDS: { key: NumKey; label: string; suffix: string; min: number; max: number; help?: string }[] = [
  { key: 'max_days_ahead', label: N_('最多提前'), suffix: N_('天'), min: 0, max: 90 },
  { key: 'min_minutes', label: N_('最短时长'), suffix: N_('分钟'), min: 15, max: 1440 },
  { key: 'max_minutes', label: N_('最长时长'), suffix: N_('分钟'), min: 15, max: 1440 },
  { key: 'default_minutes', label: N_('默认时长'), suffix: N_('分钟'), min: 15, max: 1440 },
  { key: 'max_party_size', label: N_('人数上限'), suffix: N_('人'), min: 1, max: 100 },
  { key: 'max_active_per_user', label: N_('每位顾客同时有效的预约'), suffix: N_('条'), min: 1, max: 20 },
  { key: 'hold_before_minutes', label: N_('开始前多久显示"已预定"'), suffix: N_('分钟'), min: 0, max: 720, help: N_('指定了桌位的预约，在这个时间之后桌况上显示已预定，给别的客人登记要二次确认') },
  { key: 'no_show_minutes', label: N_('超过开始时间多久算爽约'), suffix: N_('分钟'), min: 5, max: 720, help: N_('爽约后释放预留，押金不退') },
  { key: 'deposit_refund_hours', label: N_('开始前多少小时以前取消全额退押金'), suffix: N_('小时'), min: 0, max: 168 },
  { key: 'wish_max', label: N_('预约时想玩的桌游最多选'), suffix: N_('款'), min: 1, max: 10, help: N_('允许 1~10 款；顾客预约表单和后端都按这个数限制') },
  { key: 'party_max_size', label: N_('拼团最多人数上限'), suffix: N_('人'), min: 2, max: 50 },
  { key: 'party_max_active_per_user', label: N_('每位顾客同时发起的拼团'), suffix: N_('个'), min: 1, max: 20 },
  { key: 'party_deadline_minutes', label: N_('拼团开始前多久截止加入'), suffix: N_('分钟'), min: 0, max: 1440, help: N_('截止时人数不足最少人数自动取消，并通知成员') }
]

/** 预约与拼团设置（S7a spec §4.6、S7b spec §4.8，配置 rsv.settings）。押金为 0 表示不收。 */
export function ReservationRules() {
  const { t } = useT()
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
      if (fen === null) throw new Error(t('押金格式不对'))
      return unwrap(api.PUT('/api/v1/rsv/settings', { body: { ...form!, deposit_fen: fen } }))
    },
    [['rsv-settings']],
    t('已保存')
  )

  if (!form) return null
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      {FIELDS.map((f) => (
        <Space key={f.key} align='center'>
          <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>{t(f.label)}：</span>
          <InputNumber style={{ width: 180 }} min={f.min} max={f.max} suffix={t(f.suffix)} value={form[f.key]} onChange={(v) => setForm({ ...form, [f.key]: Number(v) })} />
          {f.help && <Typography.Text theme='secondary'>{t(f.help)}</Typography.Text>}
        </Space>
      ))}
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 260, textAlign: 'right' }}>{t('预约押金')}：</span>
        <Input style={{ width: 180 }} suffix={t('元')} value={deposit} onChange={(v) => setDeposit(String(v))} />
        <Typography.Text theme='secondary'>{t('0 表示不收；收押金时顾客预约后先付押金才确认，到店后原路退回')}</Typography.Text>
      </Space>
      <Typography.Text theme='secondary'>{t('店员代建的预约（电话预定）不收押金；店员取消一律全额退还。')}</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存预约与拼团设置')}
      </Button>
    </Space>
  )
}
