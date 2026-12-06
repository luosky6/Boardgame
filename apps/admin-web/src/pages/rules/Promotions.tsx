import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Checkbox, DateRangePicker, Dialog, Input, InputNumber, Radio, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { useWrite } from '../common'

type Promotion = Schemas['PromotionOut']
type Kind = 'TIME_DISCOUNT' | 'PACKAGE' | 'NEW_CUSTOMER'

interface Form {
  id?: string
  version?: number
  kind: Kind
  name: string
  stackable: boolean
  active: boolean
  range: string[]
  // 条件
  dates: string
  weekdays: number[]
  day_types: string[]
  table_type_ids: string[]
  // 优惠
  mode: string
  pay_pct: number
  money: string
  hours: number
}

export const PROMO_KIND: Record<Kind, string> = { TIME_DISCOUNT: '限时折扣', PACKAGE: '时长套餐', NEW_CUSTOMER: '新客首单' }
const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']
const DAY_TYPES: Record<string, string> = { WORKDAY: '工作日', HOLIDAY: '节假日' }

type Cfg = Record<string, unknown>

/** 一行优惠的文字说明（列表用） */
export function describePromotion(kind: string, c: Cfg, typeName: (id: string) => string): string {
  const parts: string[] = []
  const dates = (c.dates as string[] | undefined) ?? []
  const weekdays = (c.weekdays as number[] | undefined) ?? []
  const dayTypes = (c.day_types as string[] | undefined) ?? []
  const types = (c.table_type_ids as string[] | undefined) ?? []
  if (dates.length) parts.push(dates.join('、'))
  else if (weekdays.length) parts.push(`周${weekdays.map((d) => WEEKDAYS[d - 1]).join('')}`)
  if (dayTypes.length) parts.push(dayTypes.map((d) => DAY_TYPES[d]).join('、'))
  if (types.length) parts.push(types.map(typeName).join('、'))
  let effect = ''
  if (kind === 'TIME_DISCOUNT')
    effect = c.mode === 'SPECIAL' ? `特价 ${yuan(c.special_hourly_fen as number)}/小时` : `付 ${c.pay_pct as number}%`
  else if (kind === 'PACKAGE') effect = `${c.hours as number} 小时 ${yuan(c.price_fen as number)}`
  else effect = c.mode === 'AMOUNT' ? `立减 ${yuan(c.off_fen as number)}` : `付 ${c.pay_pct as number}%`
  return [parts.join(' · ') || '不限', effect].join(' → ')
}

function toForm(p?: Promotion): Form {
  const c = (p?.config ?? {}) as Cfg
  const money =
    p?.kind === 'PACKAGE'
      ? (c.price_fen as number)
      : p?.kind === 'NEW_CUSTOMER'
        ? (c.off_fen as number | undefined)
        : (c.special_hourly_fen as number | undefined)
  return {
    id: p?.id,
    version: p?.version,
    kind: (p?.kind as Kind) ?? 'TIME_DISCOUNT',
    name: p?.name ?? '',
    stackable: p?.stackable ?? false,
    active: p?.active ?? true,
    range: p?.valid_from && p.valid_to ? [p.valid_from, p.valid_to] : [],
    dates: ((c.dates as string[] | undefined) ?? []).join(', '),
    weekdays: (c.weekdays as number[] | undefined) ?? [],
    day_types: (c.day_types as string[] | undefined) ?? [],
    table_type_ids: (c.table_type_ids as string[] | undefined) ?? [],
    mode: (c.mode as string | undefined) ?? (p?.kind === 'NEW_CUSTOMER' ? 'PERCENT' : 'PERCENT'),
    pay_pct: (c.pay_pct as number | undefined) ?? 80,
    money: money ? fenToYuan(money) : '',
    hours: (c.hours as number | undefined) ?? 3
  }
}

function toConfig(f: Form): Cfg {
  const dates = f.dates
    .split(/[,，\s]+/)
    .map((d) => d.trim())
    .filter(Boolean)
  if (dates.some((d) => !/^\d{4}-\d{2}-\d{2}$/.test(d))) throw new Error('日期要写成 2026-12-24，多个用逗号隔开')
  const cond = { dates, weekdays: f.weekdays, day_types: f.day_types, table_type_ids: f.table_type_ids }
  const fen = () => {
    const v = yuanToFen(f.money)
    if (v === null) throw new Error('金额格式不对')
    return v
  }
  if (f.kind === 'TIME_DISCOUNT')
    return f.mode === 'SPECIAL' ? { ...cond, mode: 'SPECIAL', special_hourly_fen: fen() } : { ...cond, mode: 'PERCENT', pay_pct: f.pay_pct }
  if (f.kind === 'PACKAGE') {
    const { dates: _, ...rest } = cond
    return { ...rest, hours: f.hours, price_fen: fen() }
  }
  return f.mode === 'AMOUNT' ? { mode: 'AMOUNT', off_fen: fen() } : { mode: 'PERCENT', pay_pct: f.pay_pct }
}

/** 自动优惠（S10a）：限时折扣、时长套餐、新客首单。报价时自动套用，默认互斥取最便宜。 */
export function Promotions() {
  const { data = [] } = useQuery({ queryKey: ['promotions'], queryFn: () => unwrap(api.GET('/api/v1/txn/admin/promotions')) })
  const { data: types = [] } = useQuery({ queryKey: ['table-types'], queryFn: () => unwrap(api.GET('/api/v1/str/table-types')) })
  const typeName = (id: string) => types.find((t) => t.id === id)?.name ?? '已删除的桌型'
  const [form, setForm] = useState<Form>()
  const save = useWrite(
    async (f: Form) => {
      const body = {
        kind: f.kind,
        name: f.name,
        stackable: f.stackable,
        active: f.active,
        config: toConfig(f),
        valid_from: f.range[0] || null,
        valid_to: f.range[1] || null
      }
      return f.id
        ? unwrap(api.PUT('/api/v1/txn/admin/promotions/{promotion_id}', { params: { path: { promotion_id: f.id } }, body: { ...body, version: f.version as number } }))
        : unwrap(api.POST('/api/v1/txn/admin/promotions', { body }))
    },
    [['promotions']]
  )
  const set = (patch: Partial<Form>) => form && setForm({ ...form, ...patch })

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Button variant='outline' onClick={() => setForm(toForm())}>
        新建自动优惠
      </Button>
      <Table
        rowKey='id'
        size='small'
        data={data}
        columns={[
          { colKey: 'kind', title: '种类', width: 100, cell: ({ row }) => PROMO_KIND[row.kind as Kind] ?? row.kind },
          { colKey: 'name', title: '名称', width: 160 },
          { colKey: 'config', title: '条件 → 优惠', cell: ({ row }) => describePromotion(row.kind, row.config as Cfg, typeName) },
          {
            colKey: 'valid',
            title: '有效期',
            width: 200,
            cell: ({ row }) => (row.valid_from || row.valid_to ? `${row.valid_from ?? '…'} ~ ${row.valid_to ?? '…'}` : '长期')
          },
          { colKey: 'stackable', title: '叠加', width: 70, cell: ({ row }) => (row.stackable ? '可叠加' : '互斥') },
          { colKey: 'version', title: '版本', width: 60 },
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
        每个玩家在会员权益和符合条件的自动优惠中自动选最便宜的一项；都设为"可叠加"时按 会员权益 → 时长套餐 → 限时折扣 → 新客首单
        的顺序依次计算。修改后版本号加一，已经报价的订单不变。
      </Typography.Text>
      <Dialog
        width={640}
        visible={!!form}
        header={form?.id ? '编辑自动优惠' : '新建自动优惠'}
        confirmBtn={{ content: '保存', loading: save.isPending }}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
        onClose={() => setForm(undefined)}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Space>
              <Select
                style={{ width: 140 }}
                disabled={!!form.id}
                value={form.kind}
                onChange={(v) => set({ kind: v as Kind, mode: 'PERCENT' })}
                options={Object.entries(PROMO_KIND).map(([value, label]) => ({ value, label }))}
              />
              <Input placeholder='名称（顾客账单上显示）' maxlength={32} value={form.name} onChange={(v) => set({ name: String(v) })} />
            </Space>
            {form.kind !== 'NEW_CUSTOMER' && (
              <>
                {form.kind === 'TIME_DISCOUNT' && (
                  <Input
                    placeholder='指定日期（可空，如 2026-12-24, 2026-12-25；填了就不看星期几）'
                    value={form.dates}
                    onChange={(v) => set({ dates: String(v) })}
                  />
                )}
                <Space align='center'>
                  <span>星期</span>
                  <Checkbox.Group
                    value={form.weekdays}
                    onChange={(v) => set({ weekdays: v as number[] })}
                    options={WEEKDAYS.map((d, i) => ({ value: i + 1, label: d }))}
                  />
                </Space>
                <Space align='center'>
                  <span>日类型</span>
                  <Checkbox.Group
                    value={form.day_types}
                    onChange={(v) => set({ day_types: v as string[] })}
                    options={Object.entries(DAY_TYPES).map(([value, label]) => ({ value, label }))}
                  />
                </Space>
                <Select
                  multiple
                  clearable
                  placeholder='桌型（不选 = 全部）'
                  value={form.table_type_ids}
                  onChange={(v) => set({ table_type_ids: v as string[] })}
                  options={types.map((t) => ({ value: t.id, label: t.name }))}
                />
              </>
            )}
            {form.kind === 'TIME_DISCOUNT' && (
              <Space align='center'>
                <Radio.Group value={form.mode} onChange={(v) => set({ mode: String(v) })}>
                  <Radio value='PERCENT'>打折</Radio>
                  <Radio value='SPECIAL'>特价</Radio>
                </Radio.Group>
                {form.mode === 'PERCENT' ? (
                  <Space align='center'><span>顾客付</span><InputNumber min={1} max={99} suffix='%' value={form.pay_pct} onChange={(v) => set({ pay_pct: Number(v) || 1 })} /></Space>
                ) : (
                  <Input style={{ width: 180 }} suffix='元/小时' value={form.money} onChange={(v) => set({ money: String(v) })} />
                )}
              </Space>
            )}
            {form.kind === 'PACKAGE' && (
              <Space align='center'>
                <InputNumber min={1} max={24} suffix='小时' value={form.hours} onChange={(v) => set({ hours: Number(v) || 1 })} />
                <Input style={{ width: 160 }} suffix='元' placeholder='套餐价' value={form.money} onChange={(v) => set({ money: String(v) })} />
                <Typography.Text theme='secondary'>超出部分按原价，加班费照收</Typography.Text>
              </Space>
            )}
            {form.kind === 'NEW_CUSTOMER' && (
              <Space align='center'>
                <Radio.Group value={form.mode} onChange={(v) => set({ mode: String(v) })}>
                  <Radio value='PERCENT'>打折</Radio>
                  <Radio value='AMOUNT'>立减</Radio>
                </Radio.Group>
                {form.mode === 'PERCENT' ? (
                  <Space align='center'><span>顾客付</span><InputNumber min={1} max={99} suffix='%' value={form.pay_pct} onChange={(v) => set({ pay_pct: Number(v) || 1 })} /></Space>
                ) : (
                  <Input style={{ width: 160 }} suffix='元' value={form.money} onChange={(v) => set({ money: String(v) })} />
                )}
              </Space>
            )}
            <Space align='center'>
              <span>有效期</span>
              <DateRangePicker clearable value={form.range} onChange={(v) => set({ range: (v as string[]) ?? [] })} />
            </Space>
            <Checkbox checked={form.stackable} onChange={(v) => set({ stackable: v })}>
              允许与其他优惠叠加
            </Checkbox>
            <Checkbox checked={form.active} onChange={(v) => set({ active: v })}>
              启用
            </Checkbox>
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
