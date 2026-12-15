import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Dialog, Input, InputNumber, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { N_, tt, useT } from '../../i18n'
import { TIER_NAMES } from '@boardgame/badge-art'
import { fmtTime, useWrite } from '../common'
import { TierMedal } from '../rules/Points'

export const POINTS_KIND: Record<string, string> = {
  EARN_SPEND: N_('消费'),
  EARN_VISIT: N_('到店'),
  EARN_RATING: N_('评分'),
  EARN_REFERRAL: N_('邀请'),
  REDEEM: N_('兑换'),
  REDEEM_RETURN: N_('兑换退回'),
  REVERSE: N_('退款扣回'),
  EXPIRE: N_('过期'),
  ADJUST: N_('调整')
}

/** 用户积分（S18，MBR-11/12）：余额、明细、已获得的徽章；调整积分要填原因并记审计。需要 mbr.points.adjust。 */
export function UserPoints({ uid }: { uid: string }) {
  const { t } = useT()
  const [open, setOpen] = useState(false)
  const [sign, setSign] = useState<1 | -1>(1)
  const [amount, setAmount] = useState<number>()
  const [reason, setReason] = useState('')
  const { data } = useQuery({
    queryKey: ['user-points', uid],
    queryFn: () => unwrap(api.GET('/api/v1/mbr/users/{user_id}/points', { params: { path: { user_id: uid } } }))
  })
  const adjust = useWrite(
    async () => {
      if (!amount) throw new Error(t('请输入积分数'))
      if (!reason.trim()) throw new Error(t('请填写原因'))
      return unwrap(
        api.POST('/api/v1/mbr/users/{user_id}/points/adjust', {
          params: { path: { user_id: uid } },
          body: { delta: sign * amount, reason: reason.trim() }
        })
      )
    },
    [['user-points', uid]],
    t('已调整')
  )
  if (!data) return null
  return (
    <>
      <Typography.Title level='h6'>{t('积分与徽章')}</Typography.Title>
      <Space align='center'>
        <span>
          {t('积分 {{n}}', { n: data.balance })}
          {data.expiring_soon > 0 && t('（{{days}} 天内过期 {{n}}）', { n: data.expiring_soon, days: data.expiring_days })}
        </span>
        <Button size='small' variant='outline' onClick={() => (setOpen(true), setReason(''), setAmount(undefined))}>
          {t('调整积分')}
        </Button>
        <span>
          {t('徽章：')}
          {data.badges.length ? (
            <Space size={4}>
              {data.badges.map((b) => (
                <Tag key={b.code} theme='primary' variant='light' icon={<TierMedal icon={b.icon} kind={b.kind} tier={b.tier} levels={b.thresholds.length} size={18} />}>
                  {b.name}
                  {b.thresholds.length > 1 ? ` · ${t(TIER_NAMES[b.tier])}` : ''}
                </Tag>
              ))}
            </Space>
          ) : (
            t('暂无')
          )}
        </span>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={data.items}
        empty={t('暂无积分记录')}
        columns={[
          { colKey: 'created_at', title: t('时间'), width: 170, cell: ({ row }) => fmtTime(row.created_at) },
          { colKey: 'kind', title: t('类型'), width: 90, cell: ({ row }) => t(POINTS_KIND[row.kind] ?? row.kind) },
          { colKey: 'delta', title: t('积分'), width: 90, cell: ({ row }) => (row.delta > 0 ? `+${row.delta}` : row.delta) },
          { colKey: 'balance_after', title: t('余额'), width: 90 },
          { colKey: 'note', title: t('说明'), ellipsis: true, cell: ({ row }) => (/^\d{4}-\d{2}-\d{2} 到店$/.test(row.note ?? '') ? t('{{date}} 到店', { date: (row.note ?? '').slice(0, 10), ctx: 'points' }) : tt(row.note)) } // i18n-exempt 后端积分流水说明「日期 到店」，按中文原句识别
        ]}
      />
      <Dialog
        visible={open}
        header={t('调整积分')}
        confirmBtn={{ content: t('确认调整'), loading: adjust.isPending }}
        onConfirm={() => adjust.mutate(undefined, { onSuccess: () => setOpen(false) })}
        onClose={() => setOpen(false)}
      >
        <Space direction='vertical' style={{ width: '100%' }}>
          <Space>
            <Select
              style={{ width: 100 }}
              value={sign}
              onChange={(v) => setSign(v as 1 | -1)}
              options={[
                { value: 1, label: t('增加') },
                { value: -1, label: t('扣减') }
              ]}
            />
            <InputNumber style={{ width: 160 }} min={1} max={1000000} suffix={t('积分')} value={amount} onChange={(v) => setAmount(Number(v) || undefined)} />
          </Space>
          <Input placeholder={t('原因（必填，会记入审计）')} value={reason} onChange={(v) => setReason(String(v))} />
          <Typography.Text theme='secondary'>{t('明细只追加不修改；扣减不能超过当前余额。')}</Typography.Text>
        </Space>
      </Dialog>
    </>
  )
}
