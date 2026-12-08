import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, DatePicker, Dialog, Input, InputNumber, MessagePlugin, Select, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { useWrite } from '../common'
import { InActions, InAside } from './slots'

type Version = Schemas['PricingVersionOut']
type Config = Schemas['PricingConfig']
type DayType = 'WORKDAY' | 'HOLIDAY'

const STATUS: Record<string, string> = { DRAFT: '草稿', PUBLISHED: '已发布', RETIRED: '已停用' }

/** 门店时区的 MM-DD（定稿"12-15 起"） */
const mmdd = (iso: string) => {
  const p = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit' }).formatToParts(new Date(iso))
  return `${p.find((x) => x.type === 'month')?.value}-${p.find((x) => x.type === 'day')?.value}`
}
const effectiveText = (from: string | null | undefined, to: string | null | undefined) =>
  from ? (to ? `${mmdd(from)} ~ ${mmdd(to)}` : `${mmdd(from)} 起`) : '—'
const DAYS: [DayType, string][] = [
  ['WORKDAY', '工作日'],
  ['HOLIDAY', '周末节假日']
]

/** 编辑用的表单：金额用"元"字符串，提交时换算成分 */
interface RateForm {
  hourly: string
  cap: string
}
interface Form {
  id?: string
  version?: number
  name: string
  start_minutes: number
  rounding_mode: 'MINUTE' | 'BLOCK'
  block_minutes: number
  grace_minutes: number
  overtime_mode: 'NONE' | 'HOURLY' | 'FIXED'
  overtime: string
  rates: Record<DayType, Record<string, RateForm>>
}

function toForm(v: Version | undefined, typeIds: string[]): Form {
  const c = v?.config
  const rates = {} as Form['rates']
  for (const [d] of DAYS) {
    rates[d] = {}
    for (const t of typeIds) {
      const r = c?.rates?.[d]?.[t]
      rates[d][t] = { hourly: r ? fenToYuan(r.hourly_fen) : '', cap: r?.cap_fen != null ? fenToYuan(r.cap_fen) : '' }
    }
  }
  const ot = c?.overtime
  return {
    id: v?.id,
    version: v?.version,
    name: v?.name ?? '',
    start_minutes: c?.start_minutes ?? 60,
    rounding_mode: c?.rounding?.mode ?? 'MINUTE',
    block_minutes: c?.rounding?.block_minutes ?? 30,
    grace_minutes: c?.rounding?.grace_minutes ?? 0,
    overtime_mode: ot?.mode ?? 'NONE',
    overtime: ot ? fenToYuan(ot.mode === 'FIXED' ? (ot.fixed_fen ?? 0) : (ot.hourly_fen ?? 0)) : '0',
    rates
  }
}

function toConfig(f: Form): Config | string {
  const rates: Config['rates'] = {}
  for (const [d, label] of DAYS) {
    const out: Record<string, { hourly_fen: number; cap_fen: number | null }> = {}
    for (const [t, r] of Object.entries(f.rates[d])) {
      if (!r.hourly.trim()) continue
      const hourly = yuanToFen(r.hourly)
      const cap = r.cap.trim() ? yuanToFen(r.cap) : null
      if (hourly === null || (r.cap.trim() && cap === null)) return `${label}的金额格式不对（最多两位小数）`
      out[t] = { hourly_fen: hourly, cap_fen: cap }
    }
    rates[d] = out
  }
  const ot = yuanToFen(f.overtime || '0')
  if (ot === null) return '加班费金额格式不对'
  return {
    schema_version: 1,
    start_minutes: f.start_minutes,
    rounding: { mode: f.rounding_mode, block_minutes: f.block_minutes, grace_minutes: f.grace_minutes },
    overtime: {
      mode: f.overtime_mode,
      hourly_fen: f.overtime_mode === 'HOURLY' ? ot : 0,
      fixed_fen: f.overtime_mode === 'FIXED' ? ot : 0
    },
    rates
  }
}

/**
 * 价格版本（TXN-01，S5a spec §4.1）：草稿可改；发布时填生效时间并配齐所有桌型；已发布的只能复制成新草稿。
 * 玩家按开始计时的时刻选择价格版本，换版不影响已在计时的玩家。
 */
export function PricingVersions() {
  const { data = [] } = useQuery({ queryKey: ['pricing'], queryFn: () => unwrap(api.GET('/api/v1/txn/pricing-versions')) })
  const { data: types = [] } = useQuery({
    queryKey: ['table-types'],
    queryFn: () => unwrap(api.GET('/api/v1/str/table-types'))
  })
  const [form, setForm] = useState<Form>()
  const [publishing, setPublishing] = useState<Version>()
  const [effective, setEffective] = useState('')
  const typeIds = types.map((t) => t.id)
  const typeName = (id: string) => types.find((t) => t.id === id)?.name ?? '（已删除的桌型）'

  const save = useWrite(
    async (f: Form) => {
      const config = toConfig(f)
      if (typeof config === 'string') throw new Error(config)
      if (f.id)
        return unwrap(
          api.PUT('/api/v1/txn/pricing-versions/{version_id}', {
            params: { path: { version_id: f.id } },
            body: { name: f.name, config, version: f.version ?? 1 }
          })
        )
      return unwrap(api.POST('/api/v1/txn/pricing-versions', { body: { name: f.name, config } }))
    },
    [['pricing']]
  )
  const publish = useWrite(
    (v: { id: string; version: number; at: string }) =>
      unwrap(
        api.POST('/api/v1/txn/pricing-versions/{version_id}/publish', {
          params: { path: { version_id: v.id } },
          body: { effective_from: v.at, version: v.version }
        })
      ),
    [['pricing']],
    '已发布'
  )
  const copy = useWrite(
    (id: string) => unwrap(api.POST('/api/v1/txn/pricing-versions/{version_id}/copy', { params: { path: { version_id: id } } })),
    [['pricing']],
    '已复制为新草稿'
  )
  const retire = useWrite(
    (id: string) => unwrap(api.POST('/api/v1/txn/pricing-versions/{version_id}/retire', { params: { path: { version_id: id } } })),
    [['pricing']],
    '已停用'
  )

  const set = (patch: Partial<Form>) => form && setForm({ ...form, ...patch })
  const setRate = (d: DayType, t: string, patch: Partial<RateForm>) =>
    form && setForm({ ...form, rates: { ...form.rates, [d]: { ...form.rates[d], [t]: { ...form.rates[d][t], ...patch } } } })

  const rateSummary = (v: Version) =>
    DAYS.map(([d, label]) =>
      Object.entries(v.config.rates?.[d] ?? {})
        .map(([t, r]) => `${label}·${typeName(t)} ${yuan(r.hourly_fen)}/时${r.cap_fen != null ? ` 封顶${yuan(r.cap_fen)}` : ''}`)
        .join('；')
    ).join('；')

  return (
    <Space direction='vertical' style={{ width: '100%' }}>
      <InActions>
        <Button theme='primary' onClick={() => setForm(toForm(undefined, typeIds))}>
          ＋ 新建版本
        </Button>
      </InActions>
      <Typography.Text theme='secondary'>金额由后端按价格版本计算；同一时间只有一个版本生效，发布新版本时上一个自动截止。</Typography.Text>
      <Table
        className='m06-vtable'
        rowClassName={({ row }) => (row.status === 'DRAFT' ? 'is-draft' : form?.id && form.id === row.id ? 'is-editing' : '')}
        rowKey='id'
        data={data}
        columns={[
          {
            colKey: 'name',
            title: '版本',
            width: 150,
            ellipsis: true,
            cell: ({ row }) => (
              <span className='m06-ver'>
                v{row.version_no} {row.name}
              </span>
            )
          },
          {
            colKey: 'status',
            title: '状态',
            width: 90,
            cell: ({ row }) => <span className={`m06-pill m06-pill--${row.status}`}>{STATUS[row.status] ?? row.status}</span>
          },
          {
            colKey: 'effective_from',
            title: '生效时间',
            width: 130,
            ellipsis: true,
            cell: ({ row }) => effectiveText(row.effective_from, row.effective_to)
          },
          { colKey: 'rates', title: '单价', ellipsis: true, cell: ({ row }) => rateSummary(row) },
          {
            colKey: 'op',
            title: '操作',
            width: 160,
            cell: ({ row }) => (
              <span className='m06-ops'>
                {row.status === 'DRAFT' && (
                  <>
                    <a onClick={() => setForm(toForm(row, typeIds))}>编辑</a>
                    <a onClick={() => (setPublishing(row), setEffective(''))}>发布</a>
                  </>
                )}
                <a onClick={() => copy.mutate(row.id)}>复制</a>
                {row.status === 'PUBLISHED' && (
                  <a className='is-danger' onClick={() => retire.mutate(row.id)}>
                    停用
                  </a>
                )}
              </span>
            )
          }
        ]}
      />

      {form && (
        <InAside>
          <div className='m06-side'>
            <div className='m06-side__head'>
              <span>{form.id ? `编辑 v${data.find((v) => v.id === form.id)?.version_no ?? ''} · ${form.name}` : '新建价格草稿'}</span>
              <span className='m06-pill m06-pill--DRAFT'>草稿</span>
            </div>
            <div className='m06-side__body'>
            <div className='m06-side__field'>
              <span className='m06-side__label'>名称</span>
              <Input value={form.name} onChange={(v) => set({ name: String(v) })} />
            </div>
            <div className='m06-side__grid'>
              <div className='m06-side__field'>
                <span className='m06-side__label'>起步时长（分钟）</span>
                <InputNumber theme='normal' min={0} max={1440} value={form.start_minutes} onChange={(v) => set({ start_minutes: Number(v) || 0 })} />
                <span className='m06-side__small'>不满起步按起步计</span>
              </div>
              <div className='m06-side__field'>
                <span className='m06-side__label'>超出起步</span>
                <Select
                  value={form.rounding_mode}
                  onChange={(v) => set({ rounding_mode: v as Form['rounding_mode'] })}
                  options={[
                    { value: 'MINUTE', label: '按分钟折算' },
                    { value: 'BLOCK', label: '按 N 分钟向上取整' }
                  ]}
                />
              </div>
              {form.rounding_mode === 'BLOCK' && (
                <div className='m06-side__field'>
                  <span className='m06-side__label'>N（分钟）</span>
                  <InputNumber theme='normal' min={1} max={240} value={form.block_minutes} onChange={(v) => set({ block_minutes: Number(v) || 30 })} />
                </div>
              )}
              <div className='m06-side__field'>
                <span className='m06-side__label'>取整宽限（分钟）</span>
                <InputNumber theme='normal' min={0} max={120} value={form.grace_minutes} onChange={(v) => set({ grace_minutes: Number(v) || 0 })} />
              </div>
              <div className='m06-side__field'>
                <span className='m06-side__label'>打烊后加班费</span>
                <Select
                  value={form.overtime_mode}
                  onChange={(v) => set({ overtime_mode: v as Form['overtime_mode'] })}
                  options={[
                    { value: 'NONE', label: '不单独收（按正常时长）' },
                    { value: 'HOURLY', label: '每小时' },
                    { value: 'FIXED', label: '一次性加收' }
                  ]}
                />
              </div>
              {form.overtime_mode !== 'NONE' && (
                <div className='m06-side__field'>
                  <span className='m06-side__label'>加班费金额</span>
                  <Input suffix='元' value={form.overtime} onChange={(v) => set({ overtime: String(v) })} />
                </div>
              )}
            </div>
            <div className='m06-side__field'>
              <span className='m06-side__label'>每小时单价 / 当日封顶（元；封顶留空表示不封顶）</span>
              {types.map((t) => (
                <div key={t.id} className='m06-side__type'>
                  <div className='m06-side__type-head'>{t.name}</div>
                  <div className='m06-side__type-body'>
                    {DAYS.flatMap(([d, label]) => [
                      <div key={`${d}-h`} className='m06-side__field'>
                        <span className='m06-side__label'>{label}单价</span>
                        <Input value={form.rates[d][t.id]?.hourly ?? ''} onChange={(v) => setRate(d, t.id, { hourly: String(v) })} />
                      </div>,
                      <div key={`${d}-c`} className='m06-side__field'>
                        <span className='m06-side__label'>{label}封顶</span>
                        <Input value={form.rates[d][t.id]?.cap ?? ''} onChange={(v) => setRate(d, t.id, { cap: String(v) })} />
                      </div>
                    ])}
                  </div>
                </div>
              ))}
            </div>
            </div>
            <div className='m06-side__foot'>
              <Button variant='outline' onClick={() => setForm(undefined)}>
                取消
              </Button>
              <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(form, { onSuccess: () => setForm(undefined) })}>
                保存
              </Button>
            </div>
          </div>
        </InAside>
      )}

      <Dialog
        visible={!!publishing}
        header={`发布「${publishing?.name ?? ''}」`}
        confirmBtn={{ content: '发布', loading: publish.isPending }}
        onConfirm={() => {
          if (!publishing) return
          if (!effective) return MessagePlugin.warning('请选择生效时间')
          publish.mutate(
            { id: publishing.id, version: publishing.version, at: new Date(effective).toISOString() },
            { onSuccess: () => setPublishing(undefined) }
          )
        }}
        onClose={() => setPublishing(undefined)}
      >
        <Space direction='vertical'>
          <DatePicker enableTimePicker value={effective} onChange={(v) => setEffective(String(v ?? ''))} />
          <Typography.Text theme='secondary'>
            生效时间不能早于现在。之后开始计时的玩家按这个版本计费；已在计时的玩家仍按原版本。
          </Typography.Text>
        </Space>
      </Dialog>
    </Space>
  )
}
