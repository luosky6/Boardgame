import { CrumbTabs } from '../components/CrumbTabs'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import {
  Button,
  Card,
  Checkbox,
  Dialog,
  Input,
  InputNumber,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  TimePicker,
  Typography
} from 'tdesign-react'
import { api, unwrap, type Schemas } from '../api'
import { Qr, qrDataUrl } from '../components/Qr'
import { useWrite } from './common'
import { LayoutEditor } from './store/LayoutEditor'
import { LogoField } from '../components/StoreLogo'

type Store = Schemas['StoreOut']
type Table = Schemas['TableOut']
type TableType = Schemas['TableTypeOut']
type Shelf = Schemas['ShelfOut']
type TagIssued = Schemas['TagIssued']
type Hours = Schemas['WeeklyHours']
type Day = keyof Hours

const DAYS: [Day, string][] = [
  ['mon', '周一'],
  ['tue', '周二'],
  ['wed', '周三'],
  ['thu', '周四'],
  ['fri', '周五'],
  ['sat', '周六'],
  ['sun', '周日']
]
const hm = (t: string) => t.slice(0, 5)

/** M-04 门店（STR-01~05）：门店信息与营业时间、桌型、桌位与标签、货架、地图编辑器（S10b）。 */
export function StorePage() {
  return (
    <Card title='门店'>
      <CrumbTabs defaultValue='store'>
        <Tabs.TabPanel value='store' label='门店与营业时间'>
          <StoreForm />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='tables' label='桌位与标签'>
          <Tables />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='types' label='桌型'>
          <TableTypes />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='shelves' label='货架'>
          <Shelves />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='layout' label='地图编辑器' destroyOnHide>
          <LayoutEditor />
        </Tabs.TabPanel>
      </CrumbTabs>
    </Card>
  )
}

// ---------- 门店与营业时间 ----------

function StoreForm() {
  const { data } = useQuery({ queryKey: ['store'], queryFn: () => unwrap(api.GET('/api/v1/str/store')) })
  const [form, setForm] = useState<Store>()
  // logo 单独保存：门店信息版本没变时只同步 logo，不冲掉正在编辑的表单
  useEffect(() => setForm((f) => (f && data && f.version === data.version ? { ...f, logo_url: data.logo_url } : data)), [data])
  const save = useWrite(
    (s: Store) =>
      unwrap(
        api.PUT('/api/v1/str/store', {
          body: {
            name: s.name,
            address: s.address || null,
            contact_phone: s.contact_phone || null,
            business_hours: s.business_hours,
            business_day_cutoff: s.business_day_cutoff,
            quote_hold_minutes: s.quote_hold_minutes,
            version: s.version
          }
        })
      ),
    [['store']]
  )
  if (!form) return null
  const set = (patch: Partial<Store>) => setForm({ ...form, ...patch })
  const setDay = (d: Day, v: Hours[Day]) => set({ business_hours: { ...form.business_hours, [d]: v } })

  return (
    <Space direction='vertical' style={{ width: 640, paddingTop: 16 }}>
      <LogoField />
      <Typography.Text>
        门店编号 {form.code} · 时区 {form.timezone}
      </Typography.Text>
      <Input label='名称：' value={form.name} onChange={(v) => set({ name: String(v) })} />
      <Input label='地址：' value={form.address ?? ''} onChange={(v) => set({ address: String(v) })} />
      <Input label='联系电话：' value={form.contact_phone ?? ''} onChange={(v) => set({ contact_phone: String(v) })} />
      <Typography.Title level='h6'>营业时间（打烊早于或等于开门表示次日打烊）</Typography.Title>
      {DAYS.map(([d, label]) => {
        const h = form.business_hours[d]
        return (
          <Space key={d} align='center'>
            <Checkbox
              checked={!!h}
              onChange={(on) => setDay(d, on ? { open: '12:00:00', close: '02:00:00' } : null)}
            >
              {label}
            </Checkbox>
            {h ? (
              <>
                <TimePicker format='HH:mm' value={hm(h.open)} onChange={(v) => setDay(d, { ...h, open: `${v}:00` })} />
                <span>至</span>
                <TimePicker format='HH:mm' value={hm(h.close)} onChange={(v) => setDay(d, { ...h, close: `${v}:00` })} />
                {h.close <= h.open && <Tag theme='warning'>次日</Tag>}
              </>
            ) : (
              <Tag>不营业</Tag>
            )}
          </Space>
        )
      })}
      <Space align='center'>
        <span>营业日切日时刻：</span>
        <TimePicker
          format='HH:mm'
          value={hm(form.business_day_cutoff)}
          onChange={(v) => set({ business_day_cutoff: `${v}:00` })}
        />
        <Typography.Text theme='secondary'>早于这个时刻的时间算前一个营业日</Typography.Text>
      </Space>
      <Space align='center'>
        <span>结账报价保留：</span>
        <InputNumber
          min={1}
          max={120}
          value={form.quote_hold_minutes}
          onChange={(v) => set({ quote_hold_minutes: Number(v) || 10 })}
        />
        <Typography.Text theme='secondary'>分钟，过期未付款要重新报价</Typography.Text>
      </Space>
      <Button loading={save.isPending} onClick={() => save.mutate(form)}>
        保存
      </Button>
    </Space>
  )
}

// ---------- 桌型 ----------

function TableTypes() {
  const { data = [] } = useQuery({ queryKey: ['table-types'], queryFn: () => unwrap(api.GET('/api/v1/str/table-types')) })
  const [edit, setEdit] = useState<{ id?: string; code: string; name: string; sort: number }>()
  const save = useWrite(
    (t: NonNullable<typeof edit>) => {
      const body = { code: t.code, name: t.name, sort: t.sort }
      return unwrap(
        t.id
          ? api.PUT('/api/v1/str/table-types/{type_id}', { params: { path: { type_id: t.id } }, body })
          : api.POST('/api/v1/str/table-types', { body })
      )
    },
    [['table-types']]
  )
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Button onClick={() => setEdit({ code: '', name: '', sort: 0 })}>新增桌型</Button>
      <Table
        rowKey='id'
        data={data}
        columns={[
          { colKey: 'code', title: '编号' },
          { colKey: 'name', title: '名称' },
          { colKey: 'sort', title: '排序' },
          {
            colKey: 'op',
            title: '操作',
            cell: ({ row }: { row: TableType }) => (
              <Button variant='text' onClick={() => setEdit({ id: row.id, code: row.code, name: row.name, sort: row.sort })}>
                编辑
              </Button>
            )
          }
        ]}
      />
      <Dialog
        visible={!!edit}
        header={edit?.id ? '编辑桌型' : '新增桌型'}
        onClose={() => setEdit(undefined)}
        confirmLoading={save.isPending}
        onConfirm={() => edit && save.mutate(edit, { onSuccess: () => setEdit(undefined) })}
      >
        {edit && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input label='编号：' value={edit.code} onChange={(v) => setEdit({ ...edit, code: String(v) })} />
            <Input label='名称：' value={edit.name} onChange={(v) => setEdit({ ...edit, name: String(v) })} />
            <InputNumber label='排序：' value={edit.sort} onChange={(v) => setEdit({ ...edit, sort: Number(v) })} />
          </Space>
        )}
      </Dialog>
    </Space>
  )
}

// ---------- 桌位与标签 ----------

interface TableForm {
  id?: string
  version?: number
  code: string
  name: string
  short_name: string
  capacity: number
  zone: string
  table_type_id: string
}

function Tables() {
  const { data = [] } = useQuery({ queryKey: ['tables'], queryFn: () => unwrap(api.GET('/api/v1/str/tables')) })
  const { data: types = [] } = useQuery({
    queryKey: ['table-types'],
    queryFn: () => unwrap(api.GET('/api/v1/str/table-types'))
  })
  const typeName = Object.fromEntries(types.map((t) => [t.id, t.name]))
  const [edit, setEdit] = useState<TableForm>()
  const [issued, setIssued] = useState<TagIssued & { code: string }>()

  const save = useWrite(
    (t: TableForm) => {
      const body = {
        code: t.code,
        name: t.name || null,
        short_name: t.short_name || null,
        capacity: t.capacity,
        zone: t.zone || null,
        table_type_id: t.table_type_id
      }
      return unwrap(
        t.id
          ? api.PUT('/api/v1/str/tables/{table_id}', {
              params: { path: { table_id: t.id } },
              body: { ...body, version: t.version ?? 0 }
            })
          : api.POST('/api/v1/str/tables', { body })
      )
    },
    [['tables']]
  )
  const issue = useWrite(
    ({ table, kind }: { table: Table; kind: 'QR' | 'NFC' }) =>
      unwrap(
        api.POST('/api/v1/str/tables/{table_id}/tags', {
          params: { path: { table_id: table.id } },
          body: { kind }
        })
      ).then((r) => setIssued({ ...r, code: table.code })),
    [],
    '已发放新标签，旧标签已失效'
  )

  const print = () => {
    if (!issued) return
    const w = window.open('', '_blank', 'width=420,height=520')
    if (!w) return
    w.document.title = `桌位 ${issued.code}`
    w.document.body.innerHTML = `<div style="text-align:center;font-family:sans-serif">
      <h1>${issued.code}</h1><img src="${qrDataUrl(issued.url, 8)}" /><p>扫码查看桌位</p></div>`
    w.print()
  }

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Button
        disabled={!types.length}
        onClick={() => setEdit({ code: '', name: '', short_name: '', capacity: 4, zone: '', table_type_id: types[0]?.id ?? '' })}
      >
        新增桌位
      </Button>
      <Table
        rowKey='id'
        data={data}
        columns={[
          { colKey: 'code', title: '编号' },
          { colKey: 'name', title: '名称' },
          { colKey: 'short_code', title: '简称' },
          { colKey: 'type', title: '桌型', cell: ({ row }: { row: Table }) => typeName[row.table_type_id] },
          { colKey: 'capacity', title: '容量' },
          { colKey: 'zone', title: '区域' },
          {
            colKey: 'service_status',
            title: '状态',
            cell: ({ row }: { row: Table }) =>
              row.service_status === 'MAINTENANCE' ? <Tag theme='warning'>停用</Tag> : <Tag theme='success'>可用</Tag>
          },
          {
            colKey: 'op',
            title: '操作',
            cell: ({ row }: { row: Table }) => (
              <Space>
                <Button
                  variant='text'
                  onClick={() =>
                    setEdit({
                      id: row.id,
                      version: row.version,
                      code: row.code,
                      name: row.name ?? '',
                      short_name: row.short_name ?? '',
                      capacity: row.capacity,
                      zone: row.zone ?? '',
                      table_type_id: row.table_type_id
                    })
                  }
                >
                  编辑
                </Button>
                <Button variant='text' onClick={() => issue.mutate({ table: row, kind: 'QR' })}>
                  发放二维码
                </Button>
                <Button variant='text' onClick={() => issue.mutate({ table: row, kind: 'NFC' })}>
                  发放 NFC
                </Button>
              </Space>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        停用 / 恢复桌位需要填写原因，在小程序店员端操作。发放新标签后，这张桌同类的旧标签立即失效。
      </Typography.Text>

      <Dialog
        visible={!!edit}
        header={edit?.id ? '编辑桌位' : '新增桌位'}
        onClose={() => setEdit(undefined)}
        confirmLoading={save.isPending}
        onConfirm={() => edit && save.mutate(edit, { onSuccess: () => setEdit(undefined) })}
      >
        {edit && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input label='编号：' value={edit.code} onChange={(v) => setEdit({ ...edit, code: String(v) })} />
            <Input label='名称：' value={edit.name} onChange={(v) => setEdit({ ...edit, name: String(v) })} />
            <Input
              label='简称：'
              maxlength={8}
              placeholder='选填，如 T1；不填时用去掉前导零的编号'
              value={edit.short_name}
              onChange={(v) => setEdit({ ...edit, short_name: String(v) })}
            />
            <Typography.Text theme='secondary'>简称用作访客编号的桌号部分（如 T1-03），店员会念给顾客听，越短越好。</Typography.Text>
            <InputNumber
              label='容量：'
              min={1}
              max={99}
              value={edit.capacity}
              onChange={(v) => setEdit({ ...edit, capacity: Number(v) })}
            />
            <Input label='区域：' value={edit.zone} onChange={(v) => setEdit({ ...edit, zone: String(v) })} />
            <Select
              label='桌型：'
              value={edit.table_type_id}
              options={types.map((t) => ({ label: t.name, value: t.id }))}
              onChange={(v) => setEdit({ ...edit, table_type_id: String(v) })}
            />
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!issued}
        header={issued ? `桌位 ${issued.code} 的${issued.kind === 'NFC' ? ' NFC ' : ''}标签` : ''}
        onClose={() => setIssued(undefined)}
        cancelBtn={null}
        confirmBtn={issued?.kind === 'QR' ? '打印' : '完成'}
        onConfirm={() => (issued?.kind === 'QR' ? print() : setIssued(undefined))}
      >
        {issued && (
          <Space direction='vertical' align='center' style={{ width: '100%' }}>
            {issued.kind === 'QR' && <Qr text={issued.url} />}
            <Typography.Text copyable>{issued.url}</Typography.Text>
            <Typography.Text theme='secondary'>
              {issued.kind === 'NFC'
                ? '把这个链接写入 NFC 标签（NDEF URL）。链接只显示这一次。'
                : '链接只显示这一次，关闭前请打印。'}
            </Typography.Text>
          </Space>
        )}
      </Dialog>
    </Space>
  )
}

// ---------- 货架 ----------

function Shelves() {
  const { data = [] } = useQuery({ queryKey: ['shelves'], queryFn: () => unwrap(api.GET('/api/v1/str/shelves')) })
  const [edit, setEdit] = useState<{ id?: string; code: string; name: string; parent_id: string | null }>()
  const save = useWrite(
    (s: NonNullable<typeof edit>) => {
      const body = { code: s.code, name: s.name || null, parent_id: s.parent_id }
      return unwrap(
        s.id
          ? api.PUT('/api/v1/str/shelves/{shelf_id}', { params: { path: { shelf_id: s.id } }, body })
          : api.POST('/api/v1/str/shelves', { body })
      )
    },
    [['shelves']]
  )
  const racks = data.filter((s) => !s.parent_id)
  const code = Object.fromEntries(data.map((s) => [s.id, s.code]))
  // 货架在前，各层紧跟所属货架
  const rows: Shelf[] = racks.flatMap((r) => [r, ...data.filter((s) => s.parent_id === r.id)])
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Button onClick={() => setEdit({ code: '', name: '', parent_id: null })}>新增货架或层</Button>
      <Table
        rowKey='id'
        data={rows}
        columns={[
          {
            colKey: 'code',
            title: '编号',
            cell: ({ row }: { row: Shelf }) => (row.parent_id ? `　└ ${row.code}` : row.code)
          },
          { colKey: 'name', title: '名称' },
          { colKey: 'parent', title: '所属货架', cell: ({ row }: { row: Shelf }) => (row.parent_id ? code[row.parent_id] : '—') },
          {
            colKey: 'op',
            title: '操作',
            cell: ({ row }: { row: Shelf }) => (
              <Button
                variant='text'
                onClick={() => setEdit({ id: row.id, code: row.code, name: row.name ?? '', parent_id: row.parent_id ?? null })}
              >
                编辑
              </Button>
            )
          }
        ]}
      />
      <Dialog
        visible={!!edit}
        header={edit?.id ? '编辑' : '新增货架或层'}
        onClose={() => setEdit(undefined)}
        confirmLoading={save.isPending}
        onConfirm={() => edit && save.mutate(edit, { onSuccess: () => setEdit(undefined) })}
      >
        {edit && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input label='编号：' placeholder='R001 或 R001-L02' value={edit.code} onChange={(v) => setEdit({ ...edit, code: String(v) })} />
            <Input label='名称：' value={edit.name} onChange={(v) => setEdit({ ...edit, name: String(v) })} />
            <Select
              label='所属货架：'
              clearable
              placeholder='不选表示这是一个货架'
              value={edit.parent_id ?? undefined}
              options={racks.filter((r) => r.id !== edit.id).map((r) => ({ label: r.code, value: r.id }))}
              onChange={(v) => setEdit({ ...edit, parent_id: v ? String(v) : null })}
            />
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
