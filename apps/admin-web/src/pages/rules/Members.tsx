import { dictLabel } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Checkbox, Dialog, Input, InputNumber, Select, Space, Table, Tag, Textarea, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { useWrite } from '../common'
import { fmtYmdHm, N_, t, useT } from '../../i18n'

type Product = Schemas['ProductOut']
type Benefit = Schemas['BenefitConfig']
type Mode = 'FREE' | 'DISCOUNT' | 'NONE'
type DayType = 'WORKDAY' | 'HOLIDAY'

const DAYS: DayType[] = ['WORKDAY', 'HOLIDAY']
const MODES = [
  { value: 'NONE', label: N_('不适用') },
  { value: 'FREE', label: N_('免时长费') },
  { value: 'DISCOUNT', label: N_('打折') }
]

interface RuleForm {
  mode: Mode | 'INHERIT'
  rate: number
}
interface BenefitForm {
  valid_days: number
  requires_student: boolean
  rules: Record<DayType, Record<string, RuleForm>> // '' = 默认规则
  include_overtime: boolean
  daily_limit: number | null
  discount_for_others: boolean
  product_discount_pct: number
  stackable: boolean
}
interface ProductForm {
  id?: string
  version?: number
  code: string
  name: string
  price: string
  status: 'ON_SALE' | 'OFF_SALE'
  sort: number
  description: string
  benefit: BenefitForm
}

function toBenefitForm(b: Benefit | undefined, typeIds: string[]): BenefitForm {
  const rules = {} as BenefitForm['rules']
  for (const d of DAYS) {
    const day = b?.time_rules?.[d]
    rules[d] = { '': { mode: (day?.default?.mode as Mode) ?? 'NONE', rate: day?.default?.rate_pct ?? 90 } }
    for (const tid of typeIds) {
      const r = day?.by_table_type?.[tid]
      rules[d][tid] = r ? { mode: r.mode as Mode, rate: r.rate_pct ?? 90 } : { mode: 'INHERIT', rate: 90 }
    }
  }
  return {
    valid_days: b?.valid_days ?? 30,
    requires_student: b?.requires_student ?? false,
    rules,
    include_overtime: b?.include_overtime ?? false,
    daily_limit: b?.daily_limit ?? null,
    discount_for_others: b?.discount_for_others ?? false,
    product_discount_pct: b?.product_discount_pct ?? 100,
    stackable: b?.stackable ?? false
  }
}

function toBenefit(f: BenefitForm): Benefit {
  const rule = (r: RuleForm) => ({ mode: r.mode as Mode, rate_pct: r.mode === 'DISCOUNT' ? r.rate : null })
  const time_rules: Benefit['time_rules'] = {}
  for (const d of DAYS) {
    const by: Record<string, ReturnType<typeof rule>> = {}
    for (const [tid, r] of Object.entries(f.rules[d])) if (tid && r.mode !== 'INHERIT') by[tid] = rule(r)
    time_rules[d] = { default: rule(f.rules[d]['']), by_table_type: by }
  }
  return {
    schema_version: 1,
    valid_days: f.valid_days,
    requires_student: f.requires_student,
    time_rules,
    include_overtime: f.include_overtime,
    daily_limit: f.daily_limit || null,
    discount_for_others: f.discount_for_others,
    product_discount_pct: f.product_discount_pct,
    stackable: f.stackable
  }
}

const ruleText = (r?: { mode?: string; rate_pct?: number | null }) =>
  !r || r.mode === 'NONE' || !r.mode ? t('不适用') : r.mode === 'FREE' ? t('免费') : `${r.rate_pct}%`

export const benefitSummary = (b: Benefit) =>
  [
    t('{{count}} 天', { count: b.valid_days }),
    ...DAYS.map((d) => {
      const day = b.time_rules?.[d]
      const extra = Object.keys(day?.by_table_type ?? {}).length
      return extra
        ? t('{{day}}{{rule}}（{{n}} 个桌型另设）', { day: dictLabel('txn.day_type', d), rule: ruleText(day?.default), n: extra })
        : t('{{day}}{{rule}}', { day: dictLabel('txn.day_type', d), rule: ruleText(day?.default) })
    }),
    b.include_overtime ? t('含加班') : '',
    b.daily_limit ? t('每天限 {{n}}', { n: b.daily_limit }) : '',
    b.requires_student ? t('学生') : '',
    b.discount_for_others ? t('折扣可替别人用') : '',
    b.stackable ? t('可叠加') : ''
  ]
    .filter(Boolean)
    .join(' · ')

/** 权益版本表单（新建产品、新建权益版本共用） */
function BenefitEditor({
  value,
  types,
  onChange
}: {
  value: BenefitForm
  types: { id: string; name: string }[]
  onChange: (v: BenefitForm) => void
}) {
  useT()
  const set = (patch: Partial<BenefitForm>) => onChange({ ...value, ...patch })
  const setRule = (d: DayType, t: string, patch: Partial<RuleForm>) =>
    onChange({ ...value, rules: { ...value.rules, [d]: { ...value.rules[d], [t]: { ...value.rules[d][t], ...patch } } } })
  const rows = [{ id: '', name: t('默认（所有桌型）') }, ...types]
  return (
    <Space direction='vertical' style={{ width: '100%' }}>
      <Space align='center'>
        <span>{t('有效期')}</span>
        <InputNumber min={1} max={3660} value={value.valid_days} onChange={(v) => set({ valid_days: Number(v) || 1 })} />
        <span>{t('天（购买当天算第 1 天）')}</span>
        <span>{t('每天限用')}</span>
        <InputNumber
          min={0}
          max={99}
          value={value.daily_limit ?? 0}
          onChange={(v) => set({ daily_limit: Number(v) || null })}
        />
        <span>{t('人次（0 = 不限）')}</span>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={rows}
        columns={[
          { colKey: 'name', title: t('桌型'), width: 140 },
          ...DAYS.map((d) => ({
            colKey: d,
            title: t('{{day}}时长费', { day: dictLabel('txn.day_type', d) }),
            cell: ({ row }: { row: { id: string } }) => {
              const r = value.rules[d][row.id]
              const modes = MODES.map((m) => ({ ...m, label: t(m.label) }))
              const options = row.id ? [{ value: 'INHERIT', label: t('同默认') }, ...modes] : modes
              return (
                <Space>
                  <Select
                    style={{ width: 110 }}
                    value={r?.mode}
                    options={options}
                    onChange={(v) => setRule(d, row.id, { mode: v as RuleForm['mode'] })}
                  />
                  {r?.mode === 'DISCOUNT' && (
                    <InputNumber
                      style={{ width: 110 }}
                      min={1}
                      max={99}
                      suffix='%'
                      value={r.rate}
                      onChange={(v) => setRule(d, row.id, { rate: Number(v) || 90 })}
                    />
                  )}
                </Space>
              )
            }
          }))
        ]}
      />
      <Typography.Text theme='secondary'>{t('打折填实付比例：9 折填 90。')}</Typography.Text>
      <Space>
        <Checkbox checked={value.include_overtime} onChange={(v) => set({ include_overtime: v })}>
          {t('加班时段也享受')}
        </Checkbox>
        <Checkbox checked={value.requires_student} onChange={(v) => set({ requires_student: v })}>
          {t('购买需学生资格')}
        </Checkbox>
        <Checkbox checked={value.discount_for_others} onChange={(v) => set({ discount_for_others: v })}>
          {t('折扣可用于别人的玩家（会员价按付款人算时）')}
        </Checkbox>
        <Checkbox checked={value.stackable} onChange={(v) => set({ stackable: v })}>
          {t('可与其他优惠叠加')}
        </Checkbox>
      </Space>
      <Space align='center'>
        <span>{t('商品折扣（点单，S5c 起生效）')}</span>
        <InputNumber
          min={1}
          max={100}
          suffix='%'
          value={value.product_discount_pct}
          onChange={(v) => set({ product_discount_pct: Number(v) || 100 })}
        />
      </Space>
    </Space>
  )
}

/**
 * 会员产品与权益版本（MBR-01、MBR-02，S5b spec §4.1）：改售价、名称不影响已售出的卡；
 * 改权益 = 新建权益版本，之后售出的卡按新版本，已售出的仍按购买时的版本。
 */
export function MembershipProducts() {
  useT()
  const { data = [] } = useQuery({ queryKey: ['mbr-products'], queryFn: () => unwrap(api.GET('/api/v1/mbr/admin/products')) })
  const { data: types = [] } = useQuery({ queryKey: ['table-types'], queryFn: () => unwrap(api.GET('/api/v1/str/table-types')) })
  const [form, setForm] = useState<ProductForm>()
  const [benefitOf, setBenefitOf] = useState<{ product: Product; form: BenefitForm }>()
  const [historyOf, setHistoryOf] = useState<Product>()
  const typeIds = types.map((ty) => ty.id)
  const { data: history = [] } = useQuery({
    queryKey: ['mbr-benefits', historyOf?.id],
    enabled: !!historyOf,
    queryFn: () =>
      unwrap(api.GET('/api/v1/mbr/admin/products/{product_id}/benefits', { params: { path: { product_id: historyOf!.id } } }))
  })

  const save = useWrite(
    async (f: ProductForm) => {
      const price = yuanToFen(f.price)
      if (price === null) throw new Error(t('售价格式不对（最多两位小数）'))
      if (f.id)
        return unwrap(
          api.PUT('/api/v1/mbr/admin/products/{product_id}', {
            params: { path: { product_id: f.id } },
            body: {
              name: f.name,
              price_fen: price,
              status: f.status,
              sort: f.sort,
              description: f.description || null,
              version: f.version ?? 1
            }
          })
        )
      return unwrap(
        api.POST('/api/v1/mbr/admin/products', {
          body: {
            code: f.code,
            name: f.name,
            price_fen: price,
            sort: f.sort,
            description: f.description || null,
            benefit: toBenefit(f.benefit)
          }
        })
      )
    },
    [['mbr-products']]
  )
  const addBenefit = useWrite(
    (v: { id: string; form: BenefitForm }) =>
      unwrap(
        api.POST('/api/v1/mbr/admin/products/{product_id}/benefits', {
          params: { path: { product_id: v.id } },
          body: toBenefit(v.form)
        })
      ),
    [['mbr-products'], ['mbr-benefits']],
    t('已发布新权益版本')
  )

  const set = (patch: Partial<ProductForm>) => form && setForm({ ...form, ...patch })

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space>
        <Button
          onClick={() =>
            setForm({
              code: '',
              name: '',
              price: '',
              status: 'ON_SALE',
              sort: 0,
              description: '',
              benefit: toBenefitForm(undefined, typeIds)
            })
          }
        >
          {t('新建会员产品')}
        </Button>
        <Typography.Text theme='secondary'>{t('售价、权益由店长决定；演示数据里的金额是虚构的。')}</Typography.Text>
      </Space>
      <Table
        rowKey='id'
        data={data}
        tableContentWidth='960px'
        columns={[
          { colKey: 'code', title: t('编号'), width: 90 },
          { colKey: 'name', title: t('名称'), width: 140 },
          { colKey: 'price_fen', title: t('售价'), width: 120, cell: ({ row }) => yuan(row.price_fen) },
          {
            colKey: 'status',
            title: t('状态'),
            width: 110,
            cell: ({ row }) => (
              <Tag theme={row.status === 'ON_SALE' ? 'success' : 'default'}>{row.status === 'ON_SALE' ? t('在售') : t('停售')}</Tag>
            )
          },
          { colKey: 'current_version_no', title: t('权益版本'), width: 80, cell: ({ row }) => `v${row.current_version_no}` },
          { colKey: 'benefit', title: t('当前权益'), ellipsis: true, cell: ({ row }) => benefitSummary(row.benefit) },
          {
            colKey: 'op',
            title: t('操作'),
            width: 260,
            cell: ({ row }) => (
              <Space>
                <Button
                  variant='text'
                  onClick={() =>
                    setForm({
                      id: row.id,
                      version: row.version,
                      code: row.code,
                      name: row.name,
                      price: fenToYuan(row.price_fen),
                      status: row.status as ProductForm['status'],
                      sort: row.sort,
                      description: row.description ?? '',
                      benefit: toBenefitForm(row.benefit, typeIds)
                    })
                  }
                >
                  {t('编辑')}
                </Button>
                <Button variant='text' theme='primary' onClick={() => setBenefitOf({ product: row, form: toBenefitForm(row.benefit, typeIds) })}>
                  {t('改权益')}
                </Button>
                <Button variant='text' onClick={() => setHistoryOf(row)}>
                  {t('历史')}
                </Button>
              </Space>
            )
          }
        ]}
      />

      <Dialog
        visible={!!form}
        width={860}
        header={form?.id ? t('编辑会员产品') : t('新建会员产品')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
        onClose={() => setForm(undefined)}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Space>
              <Input label={t('编号：')} disabled={!!form.id} value={form.code} onChange={(v) => set({ code: String(v) })} />
              <Input label={t('名称：')} value={form.name} onChange={(v) => set({ name: String(v) })} />
              <Input label={t('售价：')} suffix={t('元')} value={form.price} onChange={(v) => set({ price: String(v) })} />
            </Space>
            <Space align='center'>
              <span>{t('排序')}</span>
              <InputNumber value={form.sort} onChange={(v) => set({ sort: Number(v) || 0 })} />
              {form.id && (
                <Select
                  style={{ width: 120 }}
                  value={form.status}
                  options={[
                    { value: 'ON_SALE', label: t('在售') },
                    { value: 'OFF_SALE', label: t('停售') }
                  ]}
                  onChange={(v) => set({ status: v as ProductForm['status'] })}
                />
              )}
            </Space>
            <Textarea placeholder={t('说明（顾客可见，可选）')} value={form.description} onChange={(v) => set({ description: String(v) })} />
            {form.id ? (
              <Typography.Text theme='secondary'>{t('权益请用"改权益"发布新版本；改售价不影响已售出的会员卡。')}</Typography.Text>
            ) : (
              <BenefitEditor value={form.benefit} types={types} onChange={(benefit) => set({ benefit })} />
            )}
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!benefitOf}
        width={860}
        header={t('「{{name}}」发布新权益版本', { name: benefitOf?.product.name ?? '' })}
        confirmBtn={{ content: t('发布'), loading: addBenefit.isPending }}
        onConfirm={() =>
          benefitOf && addBenefit.mutate({ id: benefitOf.product.id, form: benefitOf.form }, { onSuccess: () => setBenefitOf(undefined) })
        }
        onClose={() => setBenefitOf(undefined)}
      >
        {benefitOf && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Typography.Text theme='secondary'>{t('只影响之后售出的会员卡；已售出的卡始终按购买时的版本执行。')}</Typography.Text>
            <BenefitEditor value={benefitOf.form} types={types} onChange={(form) => setBenefitOf({ ...benefitOf, form })} />
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!historyOf}
        width={760}
        header={t('「{{name}}」权益版本', { name: historyOf?.name ?? '' })}
        footer={false}
        onClose={() => setHistoryOf(undefined)}
      >
        <Table
          rowKey='id'
          size='small'
          data={history}
          columns={[
            { colKey: 'version_no', title: '#', width: 50, cell: ({ row }) => `v${row.version_no}` },
            { colKey: 'created_at', title: t('发布时间'), width: 170, cell: ({ row }) => fmtYmdHm(row.created_at) },
            { colKey: 'config', title: t('权益'), cell: ({ row }) => benefitSummary(row.config) }
          ]}
        />
      </Dialog>
    </Space>
  )
}
