import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, InputNumber, Space, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'
import { N_, useT } from '../../i18n'
import { Row } from './Row'

type Settings = Schemas['GamSettings']
type Key = 'wishlist_max' | 'wish_remind_hours' | 'match_daily_max' | 'rating_min_count' | 'rate_prompt_hours'

const FIELDS: { key: Key; label: string; suffix: string; min: number; max: number; help?: string }[] = [
  { key: 'wishlist_max', label: N_('想玩清单每人最多'), suffix: N_('款'), min: 1, max: 200 },
  { key: 'wish_remind_hours', label: N_('有货提醒最少间隔'), suffix: N_('小时'), min: 1, max: 168, help: N_('同一位顾客的同一款桌游，两次提醒至少隔这么久') },
  { key: 'match_daily_max', label: N_('对局每人每天最多记'), suffix: N_('局'), min: 1, max: 100 },
  { key: 'rating_min_count', label: N_('几人评分后显示平均分'), suffix: N_('人'), min: 1, max: 20 },
  { key: 'rate_prompt_hours', label: N_('结账后多久内询问评分'), suffix: N_('小时'), min: 0, max: 72, help: N_('0 表示不询问') }
]

export function useGamSettings() {
  return useQuery({ queryKey: ['gam-settings'], queryFn: () => unwrap(api.GET('/api/v1/gam/settings')) })
}

/** 想玩、对局、评分的数量和时间规则（S28d，配置 gam.settings）：只影响之后的操作。 */
export function GameRules() {
  const { t } = useT()
  const { data } = useGamSettings()
  const [form, setForm] = useState<Settings>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/gam/settings', { body: form! })), [['gam-settings']], t('已保存'))
  if (!form) return null
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 24 }}>
      <Typography.Title level='h6'>{t('想玩、对局和评分')}</Typography.Title>
      {FIELDS.map((f) => (
        <Row key={f.key} label={t(f.label)} help={[t('允许 {{min}}~{{max}}', { min: f.min, max: f.max }), f.help && t(f.help)].filter(Boolean).join(t('；'))}>
          <InputNumber style={{ width: 180 }} min={f.min} max={f.max} suffix={t(f.suffix)} value={form[f.key]} onChange={(v) => setForm({ ...form, [f.key]: Number(v) })} />
        </Row>
      ))}
      <Typography.Text theme='secondary'>{t('改动只影响之后的操作，已有的想玩、对局和评分都保留。')}</Typography.Text>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
        {t('保存想玩、对局和评分设置')}
      </Button>
    </Space>
  )
}
