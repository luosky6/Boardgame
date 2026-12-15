import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Input, InputNumber, Space, Switch, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuanToFen } from '../../money'
import { useWrite } from '../common'
import { N_, useT } from '../../i18n'

type Settings = Schemas['RentalSettings']
type NumKey = 'max_active_per_user' | 'default_days' | 'max_days' | 'remind_hours'
type FenKey = 'deposit_fen' | 'rent_fen_per_day' | 'overdue_fen_per_day'

const NUMS: { key: NumKey; label: string; suffix: string; min: number; max: number; help?: string }[] = [
  { key: 'max_active_per_user', label: N_('每位顾客同时租借'), suffix: N_('盒'), min: 1, max: 20 },
  { key: 'default_days', label: N_('默认租期'), suffix: N_('天'), min: 1, max: 90 },
  { key: 'max_days', label: N_('最长租期（含延期）'), suffix: N_('天'), min: 1, max: 90 },
  { key: 'remind_hours', label: N_('到期前多久提醒顾客'), suffix: N_('小时'), min: 0, max: 168, help: N_('0 表示不提醒；到期后自动进入异常中心') }
]
const FENS: { key: FenKey; label: string; help: string }[] = [
  { key: 'deposit_fen', label: N_('每盒押金'), help: N_('0 表示不收；收押金时付清后才算租出，归还后原路全额退回，丢失时没收') },
  { key: 'rent_fen_per_day', label: N_('租金（每天）'), help: N_('0 表示免费；按 24 小时向上取整，至少 1 天') },
  { key: 'overdue_fen_per_day', label: N_('逾期费（每天）'), help: N_('0 表示不收；按 24 小时向上取整') }
]

/** 租借设置（S12b spec §4.7，配置 gam.rental）。费用在归还时生成待付订单，付清时计入经营收入。 */
export function RentalRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['rental-settings'], queryFn: () => unwrap(api.GET('/api/v1/gam/rental-settings')) })
  const [form, setForm] = useState<Settings>()
  const [fens, setFens] = useState<Record<FenKey, string>>({ deposit_fen: '0.00', rent_fen_per_day: '0.00', overdue_fen_per_day: '0.00' })
  useEffect(() => {
    if (data) {
      setForm(data)
      setFens({
        deposit_fen: fenToYuan(data.deposit_fen ?? 0),
        rent_fen_per_day: fenToYuan(data.rent_fen_per_day ?? 0),
        overdue_fen_per_day: fenToYuan(data.overdue_fen_per_day ?? 0)
      })
    }
  }, [data])

  const save = useWrite(
    async () => {
      const body = { ...form! }
      for (const f of FENS) {
        const fen = yuanToFen(fens[f.key])
        if (fen === null) throw new Error(t('{{label}}格式不对', { label: t(f.label) }))
        body[f.key] = fen
      }
      return unwrap(api.PUT('/api/v1/gam/rental-settings', { body }))
    },
    [['rental-settings']],
    t('已保存')
  )

  if (!form) return null
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <span style={{ display: 'inline-block', width: 220, textAlign: 'right' }}>{t('允许租借')}：</span>
        <Switch value={form.enabled ?? true} onChange={(v) => setForm({ ...form, enabled: Boolean(v) })} />
      </Space>
      {NUMS.map((f) => (
        <Space key={f.key} align='center'>
          <span style={{ display: 'inline-block', width: 220, textAlign: 'right' }}>{t(f.label)}：</span>
          <InputNumber style={{ width: 160 }} min={f.min} max={f.max} suffix={t(f.suffix)} value={form[f.key]} onChange={(v) => setForm({ ...form, [f.key]: Number(v) })} />
          {f.help && <Typography.Text theme='secondary'>{t(f.help)}</Typography.Text>}
        </Space>
      ))}
      {FENS.map((f) => (
        <Space key={f.key} align='center'>
          <span style={{ display: 'inline-block', width: 220, textAlign: 'right' }}>{t(f.label)}：</span>
          <Input style={{ width: 160 }} suffix={t('元')} value={fens[f.key]} onChange={(v) => setFens({ ...fens, [f.key]: String(v) })} />
          <Typography.Text theme='secondary'>{t(f.help)}</Typography.Text>
        </Space>
      ))}
      <Typography.Text theme='secondary'>{t('租出、归还验收、延期都在店员端"租借管理"办理；所有在架的库存都可以租。')}</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存租借设置')}
      </Button>
    </Space>
  )
}
