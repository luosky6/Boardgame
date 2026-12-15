import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Checkbox, Input, InputNumber, Select, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuanToFen } from '../../money'
import { useWrite } from '../common'
import { useT } from '../../i18n'

type Settings = Schemas['WalletSettings']
type T = ReturnType<typeof useT>['t']

interface TierForm {
  key: number
  amount: string
  bonus: string
}
interface Form {
  tiers: TierForm[]
  allow_custom: boolean
  custom_min: string
  custom_max: string
  pay_discount_pct: number
  deduct_order: NonNullable<Settings['deduct_order']>
}

function toForm(s: Settings): Form {
  return {
    tiers: (s.tiers ?? []).map((x, i) => ({ key: i, amount: fenToYuan(x.amount_fen), bonus: fenToYuan(x.bonus_fen ?? 0) })),
    allow_custom: s.allow_custom ?? false,
    custom_min: fenToYuan(s.custom_min_fen ?? 100),
    custom_max: fenToYuan(s.custom_max_fen ?? 500000),
    pay_discount_pct: s.pay_discount_pct ?? 100,
    deduct_order: s.deduct_order ?? 'PROPORTIONAL'
  }
}

function toSettings(f: Form, t: T): Settings | string {
  const tiers = []
  for (const x of f.tiers) {
    const amount = yuanToFen(x.amount)
    const bonus = yuanToFen(x.bonus || '0')
    if (!amount || bonus === null) return t('档位金额格式不对')
    tiers.push({ amount_fen: amount, bonus_fen: bonus })
  }
  const min = yuanToFen(f.custom_min)
  const max = yuanToFen(f.custom_max)
  if (!min || !max) return t('自定义金额范围格式不对')
  return {
    schema_version: 1,
    tiers,
    allow_custom: f.allow_custom,
    custom_min_fen: min,
    custom_max_fen: max,
    pay_discount_pct: f.pay_discount_pct,
    deduct_order: f.deduct_order
  }
}

/** 储值与会员规则（MBR-05、billing-rules §3.3、§4）：充值档位、储值支付折扣、扣款顺序、会员价按谁算。 */
export function WalletRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['wallet-settings'], queryFn: () => unwrap(api.GET('/api/v1/mbr/admin/wallet-settings')) })
  const { data: pricing } = useQuery({ queryKey: ['member-pricing'], queryFn: () => unwrap(api.GET('/api/v1/txn/member-pricing')) })
  const [form, setForm] = useState<Form>()
  const [identity, setIdentity] = useState<'SEAT_USER' | 'PAYER'>('SEAT_USER')
  useEffect(() => {
    if (data) setForm(toForm(data))
  }, [data])
  useEffect(() => {
    if (pricing?.identity) setIdentity(pricing.identity)
  }, [pricing])

  const save = useWrite(
    async (f: Form) => {
      const body = toSettings(f, t)
      if (typeof body === 'string') throw new Error(body)
      return unwrap(api.PUT('/api/v1/mbr/admin/wallet-settings', { body }))
    },
    [['wallet-settings']]
  )
  const saveIdentity = useWrite(
    (v: 'SEAT_USER' | 'PAYER') => unwrap(api.PUT('/api/v1/txn/member-pricing', { body: { identity: v } })),
    [['member-pricing']]
  )

  if (!form) return null
  const set = (patch: Partial<Form>) => setForm({ ...form, ...patch })
  const setTier = (key: number, patch: Partial<TierForm>) =>
    set({ tiers: form.tiers.map((x) => (x.key === key ? { ...x, ...patch } : x)) })

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Title level='h5'>{t('充值档位（充 X 送 Y）')}</Typography.Title>
      <Table
        rowKey='key'
        size='small'
        data={form.tiers}
        columns={[
          {
            colKey: 'amount',
            title: t('充值（元）'),
            cell: ({ row }) => <Input value={row.amount} onChange={(v) => setTier(row.key, { amount: String(v) })} />
          },
          {
            colKey: 'bonus',
            title: t('赠送（元）'),
            cell: ({ row }) => <Input value={row.bonus} onChange={(v) => setTier(row.key, { bonus: String(v) })} />
          },
          {
            colKey: 'op',
            title: '',
            width: 80,
            cell: ({ row }) => (
              <Button variant='text' theme='danger' onClick={() => set({ tiers: form.tiers.filter((x) => x.key !== row.key) })}>
                {t('删除')}
              </Button>
            )
          }
        ]}
      />
      <Space>
        <Button variant='outline' onClick={() => set({ tiers: [...form.tiers, { key: Date.now(), amount: '', bonus: '0' }] })}>
          {t('加一个档位')}
        </Button>
        <Checkbox checked={form.allow_custom} onChange={(v) => set({ allow_custom: v })}>
          {t('允许自定义金额（整元，不送）')}
        </Checkbox>
        {form.allow_custom && (
          <>
            <Input style={{ width: 120 }} suffix={t('元')} value={form.custom_min} onChange={(v) => set({ custom_min: String(v) })} />
            <span>~</span>
            <Input style={{ width: 120 }} suffix={t('元')} value={form.custom_max} onChange={(v) => set({ custom_max: String(v) })} />
          </>
        )}
      </Space>
      <Space align='center'>
        <span>{t('储值支付折扣（只作用于时长费；100 = 不打折）')}</span>
        <InputNumber min={1} max={100} suffix='%' value={form.pay_discount_pct} onChange={(v) => set({ pay_discount_pct: Number(v) || 100 })} />
        <span>{t('扣款顺序')}</span>
        <Select
          style={{ width: 200 }}
          value={form.deduct_order}
          onChange={(v) => set({ deduct_order: v as Form['deduct_order'] })}
          options={[
            { value: 'PROPORTIONAL', label: t('按本金和赠送的比例') },
            { value: 'PRINCIPAL_FIRST', label: t('先扣本金') },
            { value: 'BONUS_FIRST', label: t('先扣赠送') }
          ]}
        />
      </Space>
      <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(form)}>
        {t('保存储值规则')}
      </Button>

      <Typography.Title level='h5'>{t('会员价按谁算')}</Typography.Title>
      <Space align='center'>
        <Select
          style={{ width: 280 }}
          value={identity}
          onChange={(v) => setIdentity(v as typeof identity)}
          options={[
            { value: 'SEAT_USER', label: t('按玩家绑定的用户（默认）') },
            { value: 'PAYER', label: t('按付款人（结账时扫付款人会员码）') }
          ]}
        />
        <Button loading={saveIdentity.isPending} onClick={() => saveIdentity.mutate(identity)}>
          {t('保存')}
        </Button>
      </Space>
      <Typography.Text theme='secondary'>
        {t('按付款人算时：付款人本人的玩家照常用卡；别人的玩家只能用付款人"折扣可替别人用"的卡的折扣，免时长费只限本人。')}
      </Typography.Text>
    </Space>
  )
}
