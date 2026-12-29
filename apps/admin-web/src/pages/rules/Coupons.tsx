import { DictTag } from '../../dicts'
import { dictLabel, dictOptions } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Checkbox, Dialog, Divider, Input, InputNumber, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { couponSourceText } from '../../reasons'
import { useSafeWrite } from '../../pending'
import { useWrite } from '../common'
import { fmtYmdHm, t, useT } from '../../i18n'

type Template = Schemas['CouponTemplateOut']
type Kind = 'AMOUNT_OFF' | 'PERCENT_OFF' | 'HOURS'
type Cfg = Record<string, number | undefined>

interface Form {
  id?: string
  version?: number
  kind: Kind
  name: string
  threshold: string
  off: string
  pay_pct: number
  max_off: string
  hours: number
  valid_days: number
  stackable: boolean
  active: boolean
}

export function describeCoupon(kind: string, c: Cfg): string {
  if (kind === 'AMOUNT_OFF') return c.threshold_fen ? t('满 {{threshold}} 减 {{off}}', { threshold: yuan(c.threshold_fen), off: yuan(c.off_fen) }) : t('无门槛减 {{off}}', { off: yuan(c.off_fen) })
  if (kind === 'PERCENT_OFF') return t('付 {{pct}}%', { pct: c.pay_pct }) + (c.max_off_fen ? t('，最多减 {{amount}}', { amount: yuan(c.max_off_fen) }) : '')
  return t('抵扣 {{hours}} 小时时长费', { hours: c.hours })
}

function toForm(t?: Template): Form {
  const c = (t?.config ?? {}) as Cfg
  return {
    id: t?.id,
    version: t?.version,
    kind: (t?.kind as Kind) ?? 'AMOUNT_OFF',
    name: t?.name ?? '',
    threshold: c.threshold_fen ? fenToYuan(c.threshold_fen) : '',
    off: c.off_fen ? fenToYuan(c.off_fen) : '',
    pay_pct: c.pay_pct ?? 90,
    max_off: c.max_off_fen ? fenToYuan(c.max_off_fen) : '',
    hours: c.hours ?? 1,
    valid_days: t?.valid_days ?? 30,
    stackable: t?.stackable ?? false,
    active: t?.active ?? true
  }
}

function toConfig(f: Form): Cfg {
  const fen = (text: string, what: string, optional = false) => {
    if (optional && !text.trim()) return undefined
    const v = yuanToFen(text || '0')
    if (v === null) throw new Error(t('{{what}}格式不对', { what }))
    return v
  }
  if (f.kind === 'AMOUNT_OFF') return { threshold_fen: fen(f.threshold, t('门槛')), off_fen: fen(f.off, t('减免金额')) }
  if (f.kind === 'PERCENT_OFF') return { pay_pct: f.pay_pct, max_off_fen: fen(f.max_off, t('最多减'), true) }
  return { hours: f.hours }
}

/** 优惠券（S10a）：模板、按用户编号发券、查发出的券和作废。 */
export function Coupons() {
  useT()
  const { data: templates = [] } = useQuery({ queryKey: ['coupon-templates'], queryFn: () => unwrap(api.GET('/api/v1/txn/admin/coupon-templates')) })
  const [form, setForm] = useState<Form>()
  const [issue, setIssue] = useState<{ template_id: string; user_code: string; count: number; reason: string }>()
  const [userCode, setUserCode] = useState('')
  const [query, setQuery] = useState('')
  const { data: coupons = [] } = useQuery({
    queryKey: ['coupons', query],
    queryFn: () => unwrap(api.GET('/api/v1/txn/admin/coupons', { params: { query: query ? { user_code: query } : {} } }))
  })
  const [revoking, setRevoking] = useState<{ id: string; reason: string }>()

  const save = useWrite(
    async (f: Form) => {
      const body = { kind: f.kind, name: f.name, config: toConfig(f), valid_days: f.valid_days, stackable: f.stackable, active: f.active }
      return f.id
        ? unwrap(
            api.PUT('/api/v1/txn/admin/coupon-templates/{template_id}', {
              params: { path: { template_id: f.id } },
              body: { ...body, version: f.version as number }
            })
          )
        : unwrap(api.POST('/api/v1/txn/admin/coupon-templates', { body }))
    },
    [['coupon-templates']]
  )
  const nameOf = (id: string) => templates.find((tp) => tp.id === id)?.name ?? '—'
  const issuing = useSafeWrite<Schemas['CouponIssueIn'], Schemas['AdminCouponOut'][]>({
    op: 'coupon-issue',
    send: (body, key) => unwrap(api.POST('/api/v1/txn/admin/coupons/issue', { body, headers: { 'Idempotency-Key': key } })),
    text: (b) => t('给 {{user}} 发「{{name}}」{{n}} 张', { user: b.user_code, name: nameOf(b.template_id), n: b.count }),
    current: async (b) => {
      const list = await unwrap(api.GET('/api/v1/txn/admin/coupons', { params: { query: { user_code: b.user_code } } }))
      return t('后台现在查到 {{user}} 有「{{name}}」{{n}} 张。', { user: b.user_code, name: nameOf(b.template_id), n: list.filter((c) => c.template_id === b.template_id).length })
    },
    invalidate: [['coupons']],
    done: () => t('已发放')
  })
  const revoke = useWrite(
    (r: NonNullable<typeof revoking>) =>
      unwrap(api.POST('/api/v1/txn/admin/coupons/{coupon_id}/revoke', { params: { path: { coupon_id: r.id } }, body: { reason: r.reason } })),
    [['coupons']],
    t('已作废')
  )
  const set = (patch: Partial<Form>) => form && setForm({ ...form, ...patch })

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space>
        <Button variant='outline' onClick={() => setForm(toForm())}>
          {t('新建券模板')}
        </Button>
        <Button
          variant='outline'
          disabled={!templates.some((tp) => tp.active)}
          onClick={() => setIssue({ template_id: templates.find((tp) => tp.active)?.id ?? '', user_code: '', count: 1, reason: '' })}
        >
          {t('发券')}
        </Button>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={templates}
        columns={[
          { colKey: 'kind', title: t('种类'), width: 90, cell: ({ row }) => dictLabel('txn.coupon_kind', row.kind) },
          { colKey: 'name', title: t('名称'), width: 160 },
          { colKey: 'config', title: t('优惠'), cell: ({ row }) => describeCoupon(row.kind, row.config as Cfg) },
          { colKey: 'valid_days', title: t('有效天数'), width: 90 },
          { colKey: 'stackable', title: t('叠加'), width: 70, cell: ({ row }) => (row.stackable ? t('可叠加') : t('互斥')) },
          { colKey: 'active', title: t('状态'), width: 110, cell: ({ row }) => (row.active ? <Tag theme='success'>{t('启用')}</Tag> : <Tag>{t('停用')}</Tag>) },
          {
            colKey: 'op',
            title: '',
            width: 70,
            cell: ({ row }) => (
              <Button variant='text' onClick={() => setForm(toForm(row))}>
                {t('编辑')}
              </Button>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        {t('券只用于时长费，一张订单一张。结账时自动选付款人最划算的券，顾客可以在支付页换。不可叠加的券不作用于已用了会员权益或自动优惠的玩家。')}
      </Typography.Text>

      <Divider align='left'>{t('发出的券')}</Divider>
      <Space>
        <Input placeholder={t('用户编号（U 开头）')} value={userCode} onChange={(v) => setUserCode(String(v))} onEnter={() => setQuery(userCode.trim())} />
        <Button variant='outline' onClick={() => setQuery(userCode.trim())}>
          {t('查询')}
        </Button>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={coupons}
        empty={query ? t('这个用户没有券') : t('还没有发过券')}
        columns={[
          { colKey: 'name', title: t('券'), width: 160, cell: ({ row }) => row.name || nameOf(row.template_id) },
          { colKey: 'config', title: t('优惠'), cell: ({ row }) => describeCoupon(row.kind, row.config as Cfg) },
          {
            colKey: 'status',
            title: t('状态'),
            width: 110,
            cell: ({ row }) => {
              if (row.expired) return <Tag>{t('已过期')}</Tag>
              return <DictTag type='txn.coupon_status' value={row.status} />
            }
          },
          { colKey: 'issued_at', title: t('发放'), width: 150, cell: ({ row }) => fmtYmdHm(row.issued_at) },
          { colKey: 'expires_at', title: t('到期'), width: 150, cell: ({ row }) => fmtYmdHm(row.expires_at) },
          { colKey: 'reason', title: t('原因'), width: 140, ellipsis: true, cell: ({ row }) => couponSourceText(row) },
          {
            colKey: 'op',
            title: '',
            width: 70,
            cell: ({ row }) =>
              row.status === 'AVAILABLE' && (
                <Button variant='text' theme='danger' onClick={() => setRevoking({ id: row.id, reason: '' })}>
                  {t('作废')}
                </Button>
              )
          }
        ]}
      />

      <Dialog
        visible={!!form}
        header={form?.id ? t('编辑券模板') : t('新建券模板')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
        onClose={() => setForm(undefined)}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Space>
              <Select
                style={{ width: 130 }}
                disabled={!!form.id}
                value={form.kind}
                onChange={(v) => set({ kind: v as Kind })}
                options={dictOptions('txn.coupon_kind')}
              />
              <Input placeholder={t('名称')} maxlength={32} value={form.name} onChange={(v) => set({ name: String(v) })} />
            </Space>
            {form.kind === 'AMOUNT_OFF' && (
              <Space align='center'>
                <Input style={{ width: 160 }} label={t('满')} suffix={t('元')} placeholder={t('0 = 无门槛')} value={form.threshold} onChange={(v) => set({ threshold: String(v) })} />
                <Input style={{ width: 160 }} label={t('减')} suffix={t('元')} value={form.off} onChange={(v) => set({ off: String(v) })} />
              </Space>
            )}
            {form.kind === 'PERCENT_OFF' && (
              <Space align='center'>
                <Space align='center'><span>{t('顾客付')}</span><InputNumber min={1} max={99} suffix='%' value={form.pay_pct} onChange={(v) => set({ pay_pct: Number(v) || 1 })} /></Space>
                <Input style={{ width: 180 }} label={t('最多减')} suffix={t('元')} placeholder={t('可空')} value={form.max_off} onChange={(v) => set({ max_off: String(v) })} />
              </Space>
            )}
            {form.kind === 'HOURS' && (
              <Space align='center'><span>{t('抵扣')}</span><InputNumber min={1} max={24} suffix={t('小时')} value={form.hours} onChange={(v) => set({ hours: Number(v) || 1 })} /></Space>
            )}
            <Space align='center'><span>{t('发出后有效')}</span><InputNumber min={1} max={365} suffix={t('天')} value={form.valid_days} onChange={(v) => set({ valid_days: Number(v) || 1 })} /></Space>
            <Checkbox checked={form.stackable} onChange={(v) => set({ stackable: v })}>
              {t('允许与会员权益、自动优惠叠加')}
            </Checkbox>
            <Checkbox checked={form.active} onChange={(v) => set({ active: v })}>
              {t('启用（停用后不能再发）')}
            </Checkbox>
            <Typography.Text theme='secondary'>{t('修改只影响之后发出的券。')}</Typography.Text>
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!issue}
        header={t('发券')}
        confirmBtn={{ content: t('发放'), loading: issuing.busy, disabled: !!issuing.notice }}
        onConfirm={() => issue && void issuing.submit({ ...issue, reason: issue.reason || null }, () => setIssue(undefined))}
        onClose={() => setIssue(undefined)}
      >
        {issuing.notice ?? (issue && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Select
              value={issue.template_id}
              onChange={(v) => setIssue({ ...issue, template_id: v as string })}
              options={templates.filter((tp) => tp.active).map((tp) => ({ value: tp.id, label: t('{{name}}（{{desc}}）', { name: tp.name, desc: describeCoupon(tp.kind, tp.config as Cfg) }) }))}
            />
            <Input placeholder={t('用户编号（U 开头，在"用户与会员"里查）')} value={issue.user_code} onChange={(v) => setIssue({ ...issue, user_code: String(v) })} />
            <Space align='center'><span>{t('张数')}</span><InputNumber min={1} max={10} value={issue.count} onChange={(v) => setIssue({ ...issue, count: Number(v) || 1 })} /></Space>
            <Input placeholder={t('原因（可空，写进审计）')} maxlength={200} value={issue.reason} onChange={(v) => setIssue({ ...issue, reason: String(v) })} />
          </Space>
        ))}
      </Dialog>

      <Dialog
        visible={!!revoking}
        header={t('作废优惠券')}
        confirmBtn={{ content: t('作废'), theme: 'danger', loading: revoke.isPending, disabled: !revoking?.reason.trim() }}
        onConfirm={() => revoking && revoke.mutate(revoking, { onSuccess: () => setRevoking(undefined) })}
        onClose={() => setRevoking(undefined)}
      >
        {revoking && <Input placeholder={t('原因（必填）')} maxlength={200} value={revoking.reason} onChange={(v) => setRevoking({ ...revoking, reason: String(v) })} />}
      </Dialog>
    </Space>
  )
}
