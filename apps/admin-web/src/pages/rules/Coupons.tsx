import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Checkbox, Dialog, Divider, Input, InputNumber, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { fmtTime, useWrite } from '../common'

type Template = Schemas['CouponTemplateOut']
type Kind = 'AMOUNT_OFF' | 'PERCENT_OFF' | 'HOURS'
type Cfg = Record<string, number | undefined>

const KIND: Record<Kind, string> = { AMOUNT_OFF: '满减', PERCENT_OFF: '折扣', HOURS: '抵扣时长' }
const STATUS: Record<string, [string, 'success' | 'warning' | 'default' | 'danger']> = {
  AVAILABLE: ['可用', 'success'],
  LOCKED: ['结账中', 'warning'],
  USED: ['已使用', 'default'],
  REVOKED: ['已作废', 'danger']
}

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
  if (kind === 'AMOUNT_OFF') return c.threshold_fen ? `满 ${yuan(c.threshold_fen)} 减 ${yuan(c.off_fen)}` : `无门槛减 ${yuan(c.off_fen)}`
  if (kind === 'PERCENT_OFF') return `付 ${c.pay_pct}%` + (c.max_off_fen ? `，最多减 ${yuan(c.max_off_fen)}` : '')
  return `抵扣 ${c.hours} 小时时长费`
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
    if (v === null) throw new Error(`${what}格式不对`)
    return v
  }
  if (f.kind === 'AMOUNT_OFF') return { threshold_fen: fen(f.threshold, '门槛'), off_fen: fen(f.off, '减免金额') }
  if (f.kind === 'PERCENT_OFF') return { pay_pct: f.pay_pct, max_off_fen: fen(f.max_off, '最多减', true) }
  return { hours: f.hours }
}

/** 优惠券（S10a）：模板、按用户编号发券、查发出的券和作废。 */
export function Coupons() {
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
  const doIssue = useWrite(
    (b: NonNullable<typeof issue>) => unwrap(api.POST('/api/v1/txn/admin/coupons/issue', { body: { ...b, reason: b.reason || null } })),
    [['coupons']],
    '已发放'
  )
  const revoke = useWrite(
    (r: NonNullable<typeof revoking>) =>
      unwrap(api.POST('/api/v1/txn/admin/coupons/{coupon_id}/revoke', { params: { path: { coupon_id: r.id } }, body: { reason: r.reason } })),
    [['coupons']],
    '已作废'
  )
  const set = (patch: Partial<Form>) => form && setForm({ ...form, ...patch })
  const nameOf = (id: string) => templates.find((t) => t.id === id)?.name ?? '—'

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space>
        <Button variant='outline' onClick={() => setForm(toForm())}>
          新建券模板
        </Button>
        <Button
          variant='outline'
          disabled={!templates.some((t) => t.active)}
          onClick={() => setIssue({ template_id: templates.find((t) => t.active)?.id ?? '', user_code: '', count: 1, reason: '' })}
        >
          发券
        </Button>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={templates}
        columns={[
          { colKey: 'kind', title: '种类', width: 90, cell: ({ row }) => KIND[row.kind as Kind] ?? row.kind },
          { colKey: 'name', title: '名称', width: 160 },
          { colKey: 'config', title: '优惠', cell: ({ row }) => describeCoupon(row.kind, row.config as Cfg) },
          { colKey: 'valid_days', title: '有效天数', width: 90 },
          { colKey: 'stackable', title: '叠加', width: 70, cell: ({ row }) => (row.stackable ? '可叠加' : '互斥') },
          { colKey: 'active', title: '状态', width: 70, cell: ({ row }) => (row.active ? <Tag theme='success'>启用</Tag> : <Tag>停用</Tag>) },
          {
            colKey: 'op',
            title: '',
            width: 70,
            cell: ({ row }) => (
              <Button variant='text' onClick={() => setForm(toForm(row))}>
                编辑
              </Button>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        券只用于时长费，一张订单一张。结账时自动选付款人最划算的券，顾客可以在支付页换。不可叠加的券不作用于已用了会员权益或自动优惠的玩家。
      </Typography.Text>

      <Divider align='left'>发出的券</Divider>
      <Space>
        <Input placeholder='用户编号（U 开头）' value={userCode} onChange={(v) => setUserCode(String(v))} onEnter={() => setQuery(userCode.trim())} />
        <Button variant='outline' onClick={() => setQuery(userCode.trim())}>
          查询
        </Button>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={coupons}
        empty={query ? '这个用户没有券' : '还没有发过券'}
        columns={[
          { colKey: 'name', title: '券', width: 160, cell: ({ row }) => row.name || nameOf(row.template_id) },
          { colKey: 'config', title: '优惠', cell: ({ row }) => describeCoupon(row.kind, row.config as Cfg) },
          {
            colKey: 'status',
            title: '状态',
            width: 90,
            cell: ({ row }) => {
              if (row.expired) return <Tag>已过期</Tag>
              const [label, theme] = STATUS[row.status] ?? [row.status, 'default']
              return <Tag theme={theme}>{label}</Tag>
            }
          },
          { colKey: 'issued_at', title: '发放', width: 150, cell: ({ row }) => fmtTime(row.issued_at) },
          { colKey: 'expires_at', title: '到期', width: 150, cell: ({ row }) => fmtTime(row.expires_at) },
          { colKey: 'reason', title: '原因', width: 140, ellipsis: true },
          {
            colKey: 'op',
            title: '',
            width: 70,
            cell: ({ row }) =>
              row.status === 'AVAILABLE' && (
                <Button variant='text' theme='danger' onClick={() => setRevoking({ id: row.id, reason: '' })}>
                  作废
                </Button>
              )
          }
        ]}
      />

      <Dialog
        visible={!!form}
        header={form?.id ? '编辑券模板' : '新建券模板'}
        confirmBtn={{ content: '保存', loading: save.isPending }}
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
                options={Object.entries(KIND).map(([value, label]) => ({ value, label }))}
              />
              <Input placeholder='名称' maxlength={32} value={form.name} onChange={(v) => set({ name: String(v) })} />
            </Space>
            {form.kind === 'AMOUNT_OFF' && (
              <Space align='center'>
                <Input style={{ width: 160 }} label='满' suffix='元' placeholder='0 = 无门槛' value={form.threshold} onChange={(v) => set({ threshold: String(v) })} />
                <Input style={{ width: 160 }} label='减' suffix='元' value={form.off} onChange={(v) => set({ off: String(v) })} />
              </Space>
            )}
            {form.kind === 'PERCENT_OFF' && (
              <Space align='center'>
                <Space align='center'><span>顾客付</span><InputNumber min={1} max={99} suffix='%' value={form.pay_pct} onChange={(v) => set({ pay_pct: Number(v) || 1 })} /></Space>
                <Input style={{ width: 180 }} label='最多减' suffix='元' placeholder='可空' value={form.max_off} onChange={(v) => set({ max_off: String(v) })} />
              </Space>
            )}
            {form.kind === 'HOURS' && (
              <Space align='center'><span>抵扣</span><InputNumber min={1} max={24} suffix='小时' value={form.hours} onChange={(v) => set({ hours: Number(v) || 1 })} /></Space>
            )}
            <Space align='center'><span>发出后有效</span><InputNumber min={1} max={365} suffix='天' value={form.valid_days} onChange={(v) => set({ valid_days: Number(v) || 1 })} /></Space>
            <Checkbox checked={form.stackable} onChange={(v) => set({ stackable: v })}>
              允许与会员权益、自动优惠叠加
            </Checkbox>
            <Checkbox checked={form.active} onChange={(v) => set({ active: v })}>
              启用（停用后不能再发）
            </Checkbox>
            <Typography.Text theme='secondary'>修改只影响之后发出的券。</Typography.Text>
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!issue}
        header='发券'
        confirmBtn={{ content: '发放', loading: doIssue.isPending }}
        onConfirm={() => issue && doIssue.mutate(issue, { onSuccess: () => setIssue(undefined) })}
        onClose={() => setIssue(undefined)}
      >
        {issue && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Select
              value={issue.template_id}
              onChange={(v) => setIssue({ ...issue, template_id: v as string })}
              options={templates.filter((t) => t.active).map((t) => ({ value: t.id, label: `${t.name}（${describeCoupon(t.kind, t.config as Cfg)}）` }))}
            />
            <Input placeholder='用户编号（U 开头，在"用户与会员"里查）' value={issue.user_code} onChange={(v) => setIssue({ ...issue, user_code: String(v) })} />
            <Space align='center'><span>张数</span><InputNumber min={1} max={10} value={issue.count} onChange={(v) => setIssue({ ...issue, count: Number(v) || 1 })} /></Space>
            <Input placeholder='原因（可空，写进审计）' maxlength={200} value={issue.reason} onChange={(v) => setIssue({ ...issue, reason: String(v) })} />
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!revoking}
        header='作废优惠券'
        confirmBtn={{ content: '作废', theme: 'danger', loading: revoke.isPending, disabled: !revoking?.reason.trim() }}
        onConfirm={() => revoking && revoke.mutate(revoking, { onSuccess: () => setRevoking(undefined) })}
        onClose={() => setRevoking(undefined)}
      >
        {revoking && <Input placeholder='原因（必填）' maxlength={200} value={revoking.reason} onChange={(v) => setRevoking({ ...revoking, reason: String(v) })} />}
      </Dialog>
    </Space>
  )
}
