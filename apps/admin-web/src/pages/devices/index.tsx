import { CrumbTabs } from '../../components/CrumbTabs'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import {
  Alert,
  Button,
  Card,
  DateRangePicker,
  Dialog,
  Input,
  InputNumber,
  Popconfirm,
  Select,
  Space,
  Switch,
  Table,
  Tabs,
  Tag,
  Textarea,
  Typography
} from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useSession } from '../../session'
import { useWrite } from '../common'
import { fmtYmdHm, N_, t, tt, useT } from '../../i18n'
import { shift, today } from '../ops/dates'

type Device = Schemas['DeviceOut']
type Zone = Schemas['ZoneOut']
type Evidence = Schemas['Evidence']
type Settings = Schemas['IotSettings']
type ZoneKind = Schemas['ZoneIn']['kind']
type SugStatus = Schemas['SuggestionOut']['status']

const ZONE_KIND: Record<string, string> = { TABLE: N_('桌位'), SHELF: N_('货架'), OTHER: N_('其他') }
const TAG_STATE: Record<string, { label: string; theme: 'default' | 'primary' | 'success' | 'warning' | 'danger' }> = {
  UNKNOWN: { label: N_('未知'), theme: 'default' },
  CANDIDATE: { label: N_('候选'), theme: 'primary' },
  CONFIRMED: { label: N_('已确认'), theme: 'success' },
  UNCERTAIN: { label: N_('不确定'), theme: 'warning' },
  MISSING: { label: N_('没读到'), theme: 'danger' }
}
const SUG_STATUS: Record<string, string> = { OPEN: N_('待处理'), ACCEPTED: N_('已登记'), DISMISSED: N_('已忽略'), EXPIRED: N_('已过期') }

const evidenceText = (ev: Evidence[]) => (ev.length ? ev.map((e) => t('{{zone}} {{reads}} 次 {{rssi}} dBm', { zone: e.zone_code, reads: e.reads, rssi: e.avg_rssi })).join(t('；')) : '—')

/** 新密钥只显示这一次（I0 spec §3）。 */
function KeyDialog({ value, onClose }: { value?: { code: string; key: string }; onClose: () => void }) {
  const { t } = useT()
  return (
    <Dialog visible={!!value} header={t('设备 {{code}} 的密钥', { code: value?.code ?? '' })} cancelBtn={null} confirmBtn={t('我已记下')} onClose={onClose} onConfirm={onClose}>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Alert theme='warning' message={t('密钥只显示这一次，关闭后无法再查看；丢了只能换新密钥。请填到网关的配置里（请求头 X-Device-Key）。')} />
        <Typography.Text copyable code>
          {value?.key}
        </Typography.Text>
      </Space>
    </Dialog>
  )
}

function Devices({ manage }: { manage: boolean }) {
  const { t } = useT()
  const { data: devices = [] } = useQuery({ queryKey: ['iot-devices'], queryFn: () => unwrap(api.GET('/api/v1/iot/devices')), refetchInterval: 15_000 })
  const { data: zones = [] } = useQuery({ queryKey: ['iot-zones'], queryFn: () => unwrap(api.GET('/api/v1/iot/zones')) })
  const [form, setForm] = useState<{ id?: string; version?: number; code: string; name: string; active: boolean }>()
  const [ports, setPorts] = useState<{ device: Device; rows: { port?: number; zone_id?: string }[] }>()
  const [key, setKey] = useState<{ code: string; key: string }>()
  const save = useWrite(
    async (f: NonNullable<typeof form>) => {
      if (f.id) return unwrap(api.PUT('/api/v1/iot/devices/{device_id}', { params: { path: { device_id: f.id } }, body: { name: f.name, active: f.active, version: f.version! } }))
      const made = await unwrap(api.POST('/api/v1/iot/devices', { body: { code: f.code, name: f.name } }))
      setKey({ code: made.device.code, key: made.key })
      return made
    },
    [['iot-devices']]
  )
  const rotate = useWrite(
    async (d: Device) => {
      const made = await unwrap(api.POST('/api/v1/iot/devices/{device_id}/rotate-key', { params: { path: { device_id: d.id } } }))
      setKey({ code: made.device.code, key: made.key })
      return made
    },
    [['iot-devices']],
    t('已换新密钥，旧密钥立即失效')
  )
  const savePorts = useWrite(
    (p: NonNullable<typeof ports>) =>
      unwrap(
        api.PUT('/api/v1/iot/devices/{device_id}/ports', {
          params: { path: { device_id: p.device.id } },
          body: { ports: p.rows.filter((r) => r.port && r.zone_id).map((r) => ({ port: r.port!, zone_id: r.zone_id! })), version: p.device.version }
        })
      ),
    [['iot-devices']]
  )

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        {manage && <Button onClick={() => setForm({ code: '', name: '', active: true })}>{t('登记设备')}</Button>}
        <Typography.Text theme='secondary'>{t('每台读写器一条档案；天线端口对应一个识别区域。设备离线只会生成异常提醒，不会改变任何在桌记录。')}</Typography.Text>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={devices}
        empty={t('还没有设备')}
        columns={[
          { colKey: 'code', title: t('编号'), width: 110 },
          { colKey: 'name', title: t('名称'), width: 140 },
          {
            colKey: 'online',
            title: t('状态'),
            width: 110,
            cell: ({ row }) =>
              !row.active ? <Tag>{t('已停用')}</Tag> : row.online ? <Tag theme='success'>{t('在线')}</Tag> : <Tag theme='danger'>{row.last_seen_at ? t('离线') : t('未连接')}</Tag>
          },
          { colKey: 'last_seen_at', title: t('最后上报'), width: 170, cell: ({ row }) => (row.last_seen_at ? fmtYmdHm(row.last_seen_at) : '—') },
          { colKey: 'ports', title: t('天线端口'), cell: ({ row }) => (row.ports.length ? row.ports.map((p) => `${p.port} → ${p.zone_code}`).join(t('，')) : t('未配置')) },
          ...(manage
            ? [
                {
                  colKey: 'op',
                  title: t('操作'),
                  width: 270,
                  cell: ({ row }: { row: Device }) => (
                    <Space size={4}>
                      <Button variant='text' theme='primary' onClick={() => setForm({ ...row })}>
                        {t('编辑')}
                      </Button>
                      <Button variant='text' theme='primary' onClick={() => setPorts({ device: row, rows: row.ports.length ? row.ports.map((p) => ({ ...p })) : [{}] })}>
                        {t('端口')}
                      </Button>
                      <Popconfirm content={t('换新密钥后旧密钥立即失效，网关要同步改配置。继续？')} onConfirm={() => rotate.mutate(row)}>
                        <Button variant='text' theme='warning'>
                          {t('换密钥')}
                        </Button>
                      </Popconfirm>
                    </Space>
                  )
                }
              ]
            : [])
        ]}
      />
      <Dialog
        visible={!!form}
        header={form?.id ? t('编辑设备') : t('登记设备')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input placeholder={t('编号，例如 DEV-R001')} disabled={!!form.id} value={form.code} onChange={(v) => setForm({ ...form, code: String(v) })} />
            <Input placeholder={t('名称，例如 一号读写器')} maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            {form.id && (
              <Space align='center'>
                <span>{t('启用')}</span>
                <Switch value={form.active} onChange={(v) => setForm({ ...form, active: !!v })} />
                <Typography.Text theme='secondary'>{t('停用后上报会被拒绝，也不再检查离线。')}</Typography.Text>
              </Space>
            )}
          </Space>
        )}
      </Dialog>
      <Dialog
        visible={!!ports}
        header={t('天线端口 · {{code}}', { code: ports?.device.code ?? '' })}
        confirmBtn={{ content: t('保存'), loading: savePorts.isPending }}
        onClose={() => setPorts(undefined)}
        onConfirm={() => ports && savePorts.mutate(ports, { onSuccess: () => setPorts(undefined) })}
      >
        {ports && (
          <Space direction='vertical' style={{ width: '100%' }}>
            {ports.rows.map((r, i) => (
              <Space key={i} align='center'>
                <InputNumber placeholder={t('端口号')} min={1} max={16} value={r.port} onChange={(v) => setPorts({ ...ports, rows: ports.rows.map((x, j) => (j === i ? { ...x, port: Number(v) || undefined } : x)) })} />
                <Select
                  style={{ width: 220 }}
                  placeholder={t('识别区域')}
                  value={r.zone_id}
                  options={zones.map((z) => ({ value: z.id, label: `${z.code} ${z.name}` }))}
                  onChange={(v) => setPorts({ ...ports, rows: ports.rows.map((x, j) => (j === i ? { ...x, zone_id: String(v) } : x)) })}
                />
                <Button variant='text' theme='danger' onClick={() => setPorts({ ...ports, rows: ports.rows.filter((_, j) => j !== i) })}>
                  {t('删除')}
                </Button>
              </Space>
            ))}
            <Button variant='dashed' onClick={() => setPorts({ ...ports, rows: [...ports.rows, {}] })}>
              {t('加一个端口')}
            </Button>
            <Typography.Text theme='secondary'>{t('没配置的端口上报的读数会被丢弃并计数。')}</Typography.Text>
          </Space>
        )}
      </Dialog>
      <KeyDialog value={key} onClose={() => setKey(undefined)} />
    </Space>
  )
}

function Zones({ manage }: { manage: boolean }) {
  const { t } = useT()
  const { data: zones = [] } = useQuery({ queryKey: ['iot-zones'], queryFn: () => unwrap(api.GET('/api/v1/iot/zones')) })
  const { data: tables = [] } = useQuery({ queryKey: ['tables'], queryFn: () => unwrap(api.GET('/api/v1/str/tables')) })
  const [form, setForm] = useState<{ id?: string; version?: number; code: string; name: string; kind: ZoneKind; table_id?: string | null }>()
  const save = useWrite(
    (f: NonNullable<typeof form>) => {
      const table_id = f.kind === 'TABLE' ? (f.table_id ?? null) : null
      return f.id
        ? unwrap(api.PUT('/api/v1/iot/zones/{zone_id}', { params: { path: { zone_id: f.id } }, body: { name: f.name, table_id, version: f.version! } }))
        : unwrap(api.POST('/api/v1/iot/zones', { body: { code: f.code, name: f.name, kind: f.kind, table_id } }))
    },
    [['iot-zones'], ['iot-devices']]
  )
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        {manage && <Button onClick={() => setForm({ code: '', name: '', kind: 'TABLE' })}>{t('新建区域')}</Button>}
        <Typography.Text theme='secondary'>{t('桌位区域关联一张桌；只有桌位区域的确认结果会生成登记建议。')}</Typography.Text>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={zones}
        empty={t('还没有区域')}
        columns={[
          { colKey: 'code', title: t('编号'), width: 120 },
          { colKey: 'name', title: t('名称'), width: 160 },
          { colKey: 'kind', title: t('类型'), width: 80, cell: ({ row }) => t(ZONE_KIND[row.kind]) },
          { colKey: 'table_code', title: t('关联桌'), cell: ({ row }) => row.table_code ?? '—' },
          ...(manage
            ? [
                {
                  colKey: 'op',
                  title: t('操作'),
                  width: 90,
                  cell: ({ row }: { row: Zone }) => (
                    <Button variant='text' theme='primary' onClick={() => setForm({ ...row })}>
                      {t('编辑')}
                    </Button>
                  )
                }
              ]
            : [])
        ]}
      />
      <Dialog
        visible={!!form}
        header={form?.id ? t('编辑区域') : t('新建区域')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input placeholder={t('编号，例如 Z-T001')} disabled={!!form.id} value={form.code} onChange={(v) => setForm({ ...form, code: String(v) })} />
            <Input placeholder={t('名称，例如 一号桌桌面')} maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            <Select disabled={!!form.id} value={form.kind} options={Object.entries(ZONE_KIND).map(([value, label]) => ({ value, label: t(label) }))} onChange={(v) => setForm({ ...form, kind: v as ZoneKind })} />
            {form.kind === 'TABLE' && (
              <Select
                placeholder={t('关联的桌')}
                value={form.table_id ?? undefined}
                options={tables.map((tb) => ({ value: tb.id, label: `${tb.code} ${tb.name ?? ''}` }))}
                onChange={(v) => setForm({ ...form, table_id: String(v) })}
              />
            )}
          </Space>
        )}
      </Dialog>
    </Space>
  )
}

function Tags() {
  const { t } = useT()
  const { data = [] } = useQuery({ queryKey: ['iot-tags'], queryFn: () => unwrap(api.GET('/api/v1/iot/tags')), refetchInterval: 5_000 })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Text theme='secondary'>{t('推断结果只是观测：不改在桌记录、库存状态和计费。没读到不等于离开，更不会解绑。每 5 秒刷新。')}</Typography.Text>
      <Table
        rowKey='epc'
        size='small'
        data={data}
        empty={t('还没有读到已登记的 UHF 标签')}
        columns={[
          { colKey: 'copy_code', title: t('实体'), width: 170, cell: ({ row }) => `${row.copy_code} ${row.title_name}` },
          { colKey: 'epc', title: 'EPC', width: 220, ellipsis: true },
          { colKey: 'state', title: t('推断'), width: 90, cell: ({ row }) => <Tag theme={TAG_STATE[row.state].theme}>{t(TAG_STATE[row.state].label)}</Tag> },
          { colKey: 'zone_code', title: t('区域'), width: 90, cell: ({ row }) => row.zone_code ?? '—' },
          { colKey: 'last_seen_at', title: t('最后读到'), width: 170, cell: ({ row }) => (row.last_seen_at ? fmtYmdHm(row.last_seen_at) : '—') },
          { colKey: 'evidence', title: t('最近窗口读数'), cell: ({ row }) => evidenceText(row.evidence) }
        ]}
      />
    </Space>
  )
}

function Suggestions() {
  const { t } = useT()
  const [status, setStatus] = useState<SugStatus>('OPEN')
  const [dismiss, setDismiss] = useState<{ id: string; reason: string; misread: boolean }>()
  const { data = [] } = useQuery({
    queryKey: ['iot-suggestions', status],
    queryFn: () => unwrap(api.GET('/api/v1/iot/suggestions', { params: { query: { status } } })),
    refetchInterval: 5_000
  })
  const accept = useWrite(
    (id: string) => unwrap(api.POST('/api/v1/iot/suggestions/{suggestion_id}/accept', { params: { path: { suggestion_id: id } } })),
    [['iot-suggestions'], ['iot-stats']],
    t('已登记在桌')
  )
  const doDismiss = useWrite(
    (d: NonNullable<typeof dismiss>) =>
      unwrap(api.POST('/api/v1/iot/suggestions/{suggestion_id}/dismiss', { params: { path: { suggestion_id: d.id } }, body: { reason: d.reason, misread: d.misread } })),
    [['iot-suggestions'], ['iot-stats']],
    t('已忽略')
  )
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <Select style={{ width: 120 }} value={status} options={Object.entries(SUG_STATUS).map(([value, label]) => ({ value, label: t(label) }))} onChange={(v) => setStatus(v as SugStatus)} />
        <Typography.Text theme='secondary'>{t('影子模式：系统只给建议，核对桌上确实是这盒后再点「登记」；登记走和手工一样的在桌登记校验。')}</Typography.Text>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={data}
        empty={t('没有建议')}
        columns={[
          { colKey: 'created_at', title: t('时间'), width: 170, cell: ({ row }) => fmtYmdHm(row.created_at) },
          { colKey: 'copy_code', title: t('实体'), width: 180, cell: ({ row }) => `${row.copy_code} ${row.title_name}` },
          { colKey: 'table_code', title: t('建议桌'), width: 80 },
          { colKey: 'evidence', title: t('依据'), cell: ({ row }) => evidenceText(row.evidence) },
          status === 'OPEN'
            ? {
                colKey: 'op',
                title: t('操作'),
                width: 140,
                cell: ({ row }) => (
                  <Space size={4}>
                    <Popconfirm content={t('确认 {{copy}} 就在 {{table}} 桌上？', { copy: row.copy_code, table: row.table_code })} onConfirm={() => accept.mutate(row.id)}>
                      <Button variant='text' theme='primary'>
                        {t('登记')}
                      </Button>
                    </Popconfirm>
                    <Button variant='text' theme='default' onClick={() => setDismiss({ id: row.id, reason: '', misread: false })}>
                      {t('忽略')}
                    </Button>
                  </Space>
                )
              }
            : { colKey: 'close_reason', title: t('结果'), width: 220, cell: ({ row }) => `${tt(row.close_reason)}${row.misread ? t('（误读）') : ''}` }
        ]}
      />
      <Dialog
        visible={!!dismiss}
        header={t('忽略这条建议')}
        confirmBtn={{ content: t('忽略'), loading: doDismiss.isPending }}
        onClose={() => setDismiss(undefined)}
        onConfirm={() => dismiss && doDismiss.mutate(dismiss, { onSuccess: () => setDismiss(undefined) })}
      >
        {dismiss && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Textarea placeholder={t('原因（必填），例如 盒子其实在隔壁桌')} maxlength={100} value={dismiss.reason} onChange={(v) => setDismiss({ ...dismiss, reason: String(v) })} />
            <Space align='center'>
              <Switch value={dismiss.misread} onChange={(v) => setDismiss({ ...dismiss, misread: !!v })} />
              <span>{t('识别错了（计入误读率）')}</span>
            </Space>
          </Space>
        )}
      </Dialog>
    </Space>
  )
}

function Stats() {
  const { t } = useT()
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const { data } = useQuery({
    queryKey: ['iot-stats', range],
    queryFn: () => unwrap(api.GET('/api/v1/iot/shadow-stats', { params: { query: { start: range[0], end: range[1] } } }))
  })
  const items: [string, string | number][] = data
    ? [
        [t('建议'), data.suggested],
        [t('已登记'), data.accepted],
        [t('已忽略'), data.dismissed],
        [t('其中误读'), data.misread],
        [t('过期'), data.expired],
        [t('待处理'), data.open],
        [t('采纳率'), data.accept_rate == null ? '—' : `${(data.accept_rate * 100).toFixed(1)}%`]
      ]
    : []
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <DateRangePicker value={range} onChange={(v) => v.length === 2 && setRange([String(v[0]), String(v[1])])} />
        <Typography.Text theme='secondary'>{t('采纳率 = 已登记 ÷（已登记 + 已忽略），过期的不计入；用来判断能否进入下一阶段（自动绑定需另行决定）。')}</Typography.Text>
      </Space>
      <Space>
        {items.map(([label, value]) => (
          <Card key={label} bordered size='small' style={{ minWidth: 110 }}>
            <Typography.Text theme='secondary'>{label}</Typography.Text>
            <div style={{ fontSize: 22, fontWeight: 600 }}>{value}</div>
          </Card>
        ))}
      </Space>
    </Space>
  )
}

const FIELDS: { key: keyof Settings; label: string; unit: string; min: number; max: number }[] = [
  { key: 'window_seconds', label: N_('统计窗口'), unit: N_('秒'), min: 2, max: 300 },
  { key: 'min_reads', label: N_('窗口内最少读到'), unit: N_('次'), min: 1, max: 100 },
  { key: 'rssi_margin', label: N_('领先相邻区域至少'), unit: 'dB', min: 0, max: 40 },
  { key: 'confirm_seconds', label: N_('候选稳定多久确认'), unit: N_('秒'), min: 0, max: 600 },
  { key: 'missing_seconds', label: N_('多久没读到算没读到'), unit: N_('秒'), min: 10, max: 3600 },
  { key: 'suggestion_ttl_minutes', label: N_('建议多久没处理过期'), unit: N_('分钟'), min: 1, max: 240 },
  { key: 'offline_seconds', label: N_('设备多久没上报算离线'), unit: N_('秒'), min: 30, max: 3600 },
  { key: 'retention_days', label: N_('原始读数保留'), unit: N_('天'), min: 1, max: 365 }
]

function SettingsForm({ manage }: { manage: boolean }) {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['iot-settings'], queryFn: () => unwrap(api.GET('/api/v1/iot/settings')) })
  const [form, setForm] = useState<Settings>()
  const value = form ?? data
  const save = useWrite((s: Settings) => unwrap(api.PUT('/api/v1/iot/settings', { body: s })), [['iot-settings']])
  if (!value) return null
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Alert theme='info' message={t('阈值是占位默认值（open-questions），要用两桌实测数据校准。改动只影响之后的推断，不回算历史。')} />
      <Space align='center'>
        <span style={{ width: 170, display: 'inline-block' }}>{t('影子模式建议')}</span>
        <Switch disabled={!manage} value={value.binding_mode === 'SHADOW'} onChange={(v) => setForm({ ...value, binding_mode: v ? 'SHADOW' : 'OFF' })} />
        <Typography.Text theme='secondary'>{t('关闭后照常推断，但不生成登记建议。')}</Typography.Text>
      </Space>
      {FIELDS.map((f) => (
        <Space key={f.key} align='center'>
          <span style={{ width: 170, display: 'inline-block' }}>{t(f.label)}</span>
          <InputNumber disabled={!manage} min={f.min} max={f.max} value={value[f.key] as number} onChange={(v) => setForm({ ...value, [f.key]: Number(v) })} />
          <span>{t(f.unit)}</span>
        </Space>
      ))}
      {manage && (
        <Button loading={save.isPending} disabled={!form} onClick={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}>
          {t('保存设置')}
        </Button>
      )}
    </Space>
  )
}

/** M-14 设备（IoT I0，I0 spec §9）：读写器与天线端口、识别区域、标签推断、影子模式建议与统计、阈值设置。 */
export function DevicesPage() {
  const { t } = useT()
  const { can } = useSession()
  const manage = can('iot.manage')
  return (
    <Card title={t('设备')}>
      <CrumbTabs defaultValue='devices'>
        <Tabs.TabPanel value='devices' label={t('设备与端口')}>
          <Devices manage={manage} />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='zones' label={t('区域')}>
          <Zones manage={manage} />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='tags' label={t('标签')}>
          <Tags />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='suggestions' label={t('建议')}>
          <Suggestions />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='stats' label={t('统计')}>
          <Stats />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='settings' label={t('设置')}>
          <SettingsForm manage={manage} />
        </Tabs.TabPanel>
      </CrumbTabs>
    </Card>
  )
}
