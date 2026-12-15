import { useState } from 'react'
import { Button, Dialog, Input, InputNumber, Select, Space, Table } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { yuan, yuanToFen } from '../../money'
import { useSession } from '../../session'
import { fmtTime, useWrite } from '../common'
import { Empty, Pill, Section } from '../../components/Detail'
import { N_, tt, useT } from '../../i18n'
import type { CopyDetail } from './shared'

type Maint = Schemas['MaintenanceOut']
type Item = Schemas['ManifestItem']

export const MAINT_KIND: Record<Maint['kind'], string> = { REPAIR: N_('修补'), PARTS: N_('补配件'), CLEAN: N_('清洁'), OTHER: N_('其他') }
const END_REASON: Record<string, string> = {
  MOVED: N_('改桌'),
  CORRECTED: N_('修正桌号'),
  RESHELVED: N_('归位'),
  TABLE_RELEASED: N_('桌位释放'),
  MAINTENANCE: N_('送修')
}

/** 配件清单（GAM-08）：店长编辑，带版本号防覆盖 */
export function ManifestSection({ copy }: { copy: CopyDetail }) {
  const { t } = useT()
  const { can } = useSession()
  const [items, setItems] = useState<Item[]>()
  const save = useWrite(
    () =>
      unwrap(
        api.PUT('/api/v1/gam/copies/{copy_id}/manifest', {
          params: { path: { copy_id: copy.id } },
          body: { items: (items ?? []).filter((i) => i.name.trim()), version: copy.manifest?.version ?? 0 }
        })
      ),
    [['gam']]
  )
  const rows = copy.manifest?.items ?? []
  return (
    <Section
      title={rows.length ? t('配件清单 · {{n}} 项', { n: rows.length }) : t('配件清单')}
      extra={
        can('gam.catalog.manage') &&
        copy.status !== 'RETIRED' && (
          <Button variant='text' onClick={() => setItems(rows.length ? rows.map((r) => ({ ...r })) : [{ name: '', qty: 1 }])}>
            {rows.length ? t('编辑') : t('＋ 录入')}
          </Button>
        )
      }
    >
      {rows.length ? (
        <div className='detail-toolbar'>
          {rows.map((r, i) => (
            <Pill key={i}>
              {r.name} ×{r.qty}
            </Pill>
          ))}
        </div>
      ) : (
        <Empty>{t('还没有录入；录入后，归还时可以按清单清点配件')}</Empty>
      )}
      <Dialog
        visible={!!items}
        header={t('编辑配件清单')}
        width={520}
        confirmLoading={save.isPending}
        onClose={() => setItems(undefined)}
        onConfirm={() => save.mutate(undefined, { onSuccess: () => setItems(undefined) })}
      >
        {items && (
          <Space direction='vertical' style={{ width: '100%' }}>
            {items.map((it, i) => (
              <Space key={i} align='center'>
                <Input style={{ width: 260 }} placeholder={t('配件名称，例如：资源卡')} maxlength={64} value={it.name} onChange={(v) => setItems(items.map((x, j) => (j === i ? { ...x, name: String(v) } : x)))} />
                <InputNumber style={{ width: 120 }} min={1} max={9999} value={it.qty} onChange={(v) => setItems(items.map((x, j) => (j === i ? { ...x, qty: Number(v) || 1 } : x)))} />
                <Button variant='text' theme='danger' onClick={() => setItems(items.filter((_, j) => j !== i))}>
                  {t('删除')}
                </Button>
              </Space>
            ))}
            <Button variant='dashed' disabled={items.length >= 100} onClick={() => setItems([...items, { name: '', qty: 1 }])}>
              {t('加一项')}
            </Button>
          </Space>
        )}
      </Dialog>
    </Section>
  )
}

/** 维修档案（GAM-08）：送修时自动开、上架时自动结束；这里可补记、改费用、手动结束 */
export function MaintenanceSection({ copy }: { copy: CopyDetail }) {
  const { t } = useT()
  const { can } = useSession()
  const [form, setForm] = useState<{ id?: string; kind: Maint['kind']; description: string; cost: string }>()
  const save = useWrite(
    async () => {
      const f = form!
      const cost = f.cost.trim() ? yuanToFen(f.cost) : null
      if (f.cost.trim() && cost === null) throw new Error(t('费用格式不对'))
      if (!f.description.trim()) throw new Error(t('请填写说明'))
      return f.id
        ? unwrap(api.PATCH('/api/v1/gam/maintenance/{record_id}', { params: { path: { record_id: f.id } }, body: { description: f.description.trim(), cost_fen: cost, close: false } }))
        : unwrap(api.POST('/api/v1/gam/copies/{copy_id}/maintenance', { params: { path: { copy_id: copy.id } }, body: { kind: f.kind, description: f.description.trim(), cost_fen: cost } }))
    },
    [['gam']]
  )
  const close = useWrite(
    (id: string) => unwrap(api.PATCH('/api/v1/gam/maintenance/{record_id}', { params: { path: { record_id: id } }, body: { close: true } })),
    [['gam']],
    t('已结束')
  )
  const editable = can('gam.copy.status')
  return (
    <Section
      title={t('维修记录')}
      flush={(copy.maintenance ?? []).length > 0}
      extra={
        editable &&
        copy.status !== 'RETIRED' && (
          <Button variant='text' onClick={() => setForm({ kind: 'PARTS', description: '', cost: '' })}>
            {t('＋ 新增')}
          </Button>
        )
      }
    >
      {(copy.maintenance ?? []).length === 0 && <Empty>{t('没有维修记录')}</Empty>}
      {(copy.maintenance ?? []).length > 0 && (
      <Table
        rowKey='id'
        size='small'
        data={copy.maintenance ?? []}
        columns={[
          { colKey: 'kind', title: t('类型'), width: 80, cell: ({ row }: { row: Maint }) => t(MAINT_KIND[row.kind]) },
          { colKey: 'description', title: t('说明'), ellipsis: true, cell: ({ row }) => tt(row.description) },
          { colKey: 'cost_fen', title: t('费用'), width: 90, cell: ({ row }: { row: Maint }) => (row.cost_fen != null ? yuan(row.cost_fen) : '—') },
          { colKey: 'opened_at', title: t('开始'), cell: ({ row }: { row: Maint }) => fmtTime(row.opened_at) },
          { colKey: 'closed_at', title: t('结束'), cell: ({ row }: { row: Maint }) => (row.closed_at ? fmtTime(row.closed_at) : t('进行中')) },
          {
            colKey: 'op',
            title: t('操作'),
            width: 110,
            cell: ({ row }: { row: Maint }) =>
              editable && (
                <Space size={4}>
                  <Button variant='text' size='small' onClick={() => setForm({ id: row.id, kind: row.kind, description: row.description, cost: row.cost_fen != null ? (row.cost_fen / 100).toFixed(2) : '' })}>
                    {t('编辑')}
                  </Button>
                  {!row.closed_at && (
                    <Button variant='text' size='small' onClick={() => close.mutate(row.id)}>
                      {t('结束')}
                    </Button>
                  )}
                </Space>
              )
          }
        ]}
      />
      )}
      <Dialog
        visible={!!form}
        header={form?.id ? t('编辑维修记录') : t('新增维修记录')}
        confirmLoading={save.isPending}
        onClose={() => setForm(undefined)}
        onConfirm={() => save.mutate(undefined, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            {!form.id && (
              <Select
                label={t('类型：')}
                value={form.kind}
                options={Object.entries(MAINT_KIND).map(([value, label]) => ({ value, label: t(label) }))}
                onChange={(v) => setForm({ ...form, kind: v as Maint['kind'] })}
              />
            )}
            <Input label={t('说明：')} maxlength={500} value={form.description} onChange={(v) => setForm({ ...form, description: String(v) })} />
            <Input label={t('费用：')} suffix={t('元')} placeholder={t('选填')} value={form.cost} onChange={(v) => setForm({ ...form, cost: String(v) })} />
          </Space>
        )}
      </Dialog>
    </Section>
  )
}

/** 在桌记录（最近 20 条） */
export function PlacementHistory({ copy }: { copy: CopyDetail }) {
  const { t } = useT()
  type P = Schemas['PlacementOut']
  const rows = copy.placements ?? []
  return (
    <Section title={t('在桌记录')} flush={rows.length > 0}>
      {rows.length === 0 ? (
        <Empty>{t('还没有在桌记录')}</Empty>
      ) : (
      <Table
        rowKey='id'
        size='small'
        data={rows}
        columns={[
          { colKey: 'table_code', title: t('桌'), width: 80 },
          { colKey: 'placed_by_type', title: t('登记'), width: 80, cell: ({ row }: { row: P }) => ({ USER: t('顾客'), STAFF: t('店员'), RFID: 'RFID' })[row.placed_by_type] },
          { colKey: 'placed_at', title: t('开始'), cell: ({ row }: { row: P }) => fmtTime(row.placed_at) },
          { colKey: 'ended_at', title: t('结束'), cell: ({ row }: { row: P }) => (row.ended_at ? `${fmtTime(row.ended_at)} · ${(END_REASON[row.end_reason ?? ''] ? t(END_REASON[row.end_reason ?? '']) : row.end_reason)}` : t('当前')) }
        ]}
      />
      )}
    </Section>
  )
}
