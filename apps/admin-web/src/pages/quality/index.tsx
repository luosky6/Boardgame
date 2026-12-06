import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Card, DateRangePicker, Dialog, Input, InputNumber, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useSession } from '../../session'
import { fmtTime, useWrite } from '../common'
import { shift, today } from '../ops/dates'

type Issue = Schemas['QualityIssueOut']
type Settings = Schemas['DatSettings']

export const KIND_TEXT: Record<string, string> = {
  LONG_SEAT: '计时超长',
  OPEN_PAST_DAY: '前一营业日未结束',
  EVENT_FAILED: '事件投递失败',
  JOB_FAILING: '定时任务报错',
  TRACK_SKEW: '埋点时钟偏差',
  BACKUP_STALE: '备份过期'
}
const STATUS: Record<string, { label: string; theme: 'warning' | 'success' | 'default' }> = {
  OPEN: { label: '未处理', theme: 'warning' },
  RESOLVED: { label: '已恢复', theme: 'success' },
  IGNORED: { label: '已忽略', theme: 'default' }
}

/** 比率显示：分母为 0 时是缺失（—），不是 0（metrics §1） */
const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${Math.round(v * 1000) / 10}%`)

function issueText(i: Issue): string {
  const d = i.detail as Record<string, unknown>
  switch (i.kind) {
    case 'LONG_SEAT':
      return `玩家 …${i.ref_id.slice(-6)} 计时 ${Math.round(Number(d.minutes) / 6) / 10} 小时`
    case 'OPEN_PAST_DAY':
      return `玩家 …${i.ref_id.slice(-6)} 到下一个营业日还没结账`
    case 'EVENT_FAILED':
      return `${String(d.event_type)} 投递 ${String(d.attempts)} 次失败`
    case 'JOB_FAILING':
      return `任务 ${i.ref_id} 最近一次执行报错（详情看服务器日志）`
    case 'TRACK_SKEW':
      return `${String(d.skewed)} / ${String(d.events)} 条埋点手机时间不准`
    case 'BACKUP_STALE':
      return d.latest ? `最新备份 ${fmtTime(String(d.latest))}` : '备份目录里没有备份'
    default:
      return i.ref_id
  }
}

function Daily() {
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const { data, error } = useQuery({
    queryKey: ['dat-quality-daily', range],
    queryFn: () => unwrap(api.GET('/api/v1/dat/quality/daily', { params: { query: { start: range[0], end: range[1] } } }))
  })
  return (
    <Card title='每日采集覆盖率' bordered>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space align='center'>
          <DateRangePicker value={range} onChange={(v) => v.length === 2 && setRange([String(v[0]), String(v[1])])} />
          {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
        </Space>
        <Table
          rowKey='day'
          size='small'
          data={[...(data?.days ?? [])].reverse()}
          columns={[
            { colKey: 'day', title: '营业日', width: 110 },
            { colKey: 'seats', title: '玩家', width: 70 },
            { colKey: 'bind_rate', title: '绑定率', width: 80, cell: ({ row }) => pct(row.bind_rate) },
            { colKey: 'correction_rate', title: '修正率', width: 80, cell: ({ row }) => pct(row.correction_rate) },
            {
              colKey: 'open_seats',
              title: '未结束',
              width: 80,
              cell: ({ row }) => (row.open_seats && row.day < today() ? <Typography.Text theme='error'>{row.open_seats}</Typography.Text> : row.open_seats)
            },
            { colKey: 'table_sessions', title: '开台', width: 70 },
            { colKey: 'placement_coverage', title: '在桌覆盖率', width: 100, cell: ({ row }) => pct(row.placement_coverage) },
            { colKey: 'track_events', title: '埋点', width: 80 },
            { colKey: 'skew_rate', title: '时钟偏差', width: 90, cell: ({ row }) => pct(row.skew_rate) },
            { colKey: 'open_issues', title: '待处理问题', width: 100 }
          ]}
        />
        <Typography.Text theme='secondary'>
          “—”表示当天没有可计算的记录（缺失不等于 0）。在桌覆盖率 = 有在桌记录的开台 ÷ 开台；时钟偏差 = 手机时间与服务器相差超过 7
          天、改用服务器时间的埋点比例。
        </Typography.Text>
      </Space>
    </Card>
  )
}

function Issues() {
  const [status, setStatus] = useState<string>('OPEN')
  const [kind, setKind] = useState<string>('')
  const [ignoring, setIgnoring] = useState<Issue>()
  const [reason, setReason] = useState('')
  const { data, error } = useQuery({
    queryKey: ['dat-quality-issues', status, kind],
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/dat/quality/issues', {
          params: {
            query: { status: (status || undefined) as Issue['status'] | undefined, kind: (kind || undefined) as Issue['kind'] | undefined, limit: 200 }
          }
        })
      )
  })
  const ignore = useWrite(
    () => unwrap(api.POST('/api/v1/dat/quality/issues/{issue_id}/ignore', { params: { path: { issue_id: ignoring!.id } }, body: { reason: reason.trim() } })),
    [['dat-quality-issues'], ['dat-quality-daily']],
    '已忽略'
  )
  return (
    <Card title='质量问题' bordered>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space>
          <Select
            style={{ width: 140 }}
            value={status}
            onChange={(v) => setStatus(String(v ?? ''))}
            options={[{ label: '全部状态', value: '' }, ...Object.entries(STATUS).map(([value, s]) => ({ label: s.label, value }))]}
          />
          <Select
            style={{ width: 180 }}
            value={kind}
            onChange={(v) => setKind(String(v ?? ''))}
            options={[{ label: '全部种类', value: '' }, ...Object.entries(KIND_TEXT).map(([value, label]) => ({ label, value }))]}
          />
          {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
        </Space>
        <Table
          rowKey='id'
          size='small'
          data={data ?? []}
          empty='没有问题'
          pagination={{ defaultPageSize: 20, total: data?.length ?? 0 }}
          columns={[
            { colKey: 'status', title: '状态', width: 90, cell: ({ row }) => <Tag theme={STATUS[row.status].theme}>{STATUS[row.status].label}</Tag> },
            { colKey: 'kind', title: '种类', width: 140, cell: ({ row }) => KIND_TEXT[row.kind] ?? row.kind },
            { colKey: 'detail', title: '说明', cell: ({ row }) => issueText(row) },
            { colKey: 'business_day', title: '营业日', width: 110, cell: ({ row }) => row.business_day ?? '—' },
            { colKey: 'first_seen_at', title: '首次发现', width: 170, cell: ({ row }) => fmtTime(row.first_seen_at) },
            {
              colKey: 'op',
              title: '',
              width: 160,
              cell: ({ row }) =>
                row.status === 'OPEN' ? (
                  <Button size='small' variant='text' onClick={() => (setIgnoring(row), setReason(''))}>
                    忽略
                  </Button>
                ) : (
                  <Typography.Text theme='secondary'>{row.ignore_reason ?? (row.resolved_at ? `${fmtTime(row.resolved_at)} 恢复` : '')}</Typography.Text>
                )
            }
          ]}
        />
        <Typography.Text theme='secondary'>每小时自动检查最近 7 个营业日；条件消失的问题自动变为已恢复，再次出现时重新打开；忽略的不再提醒。</Typography.Text>
      </Space>
      {ignoring && (
        <Dialog
          visible
          header={`忽略：${KIND_TEXT[ignoring.kind]}`}
          onClose={() => setIgnoring(undefined)}
          confirmBtn={{ content: '忽略', disabled: !reason.trim() }}
          confirmLoading={ignore.isPending}
          onConfirm={() => ignore.mutate(undefined, { onSuccess: () => setIgnoring(undefined) })}
        >
          <Space direction='vertical' style={{ width: '100%' }}>
            <Typography.Text>{issueText(ignoring)}</Typography.Text>
            <Input placeholder='原因（必填，记入审计）' value={reason} maxlength={200} onChange={(v) => setReason(String(v))} />
          </Space>
        </Dialog>
      )}
    </Card>
  )
}

function Thresholds() {
  const { can } = useSession()
  const { data } = useQuery({ queryKey: ['dat-settings'], queryFn: () => unwrap(api.GET('/api/v1/dat/settings')) })
  const [f, setF] = useState<Settings>()
  useEffect(() => {
    if (data) setF(data)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/dat/settings', { body: f! })), [['dat-settings']])
  if (!f) return null
  const editable = can('plt.config.manage')
  return (
    <Card title='检查阈值' bordered>
      <Space align='center' breakLine>
        <span>计时超过</span>
        <InputNumber disabled={!editable} min={1} max={72} value={f.long_seat_hours} onChange={(v) => setF({ ...f, long_seat_hours: Number(v) })} />
        <span>小时算超长；埋点时钟偏差超过</span>
        <InputNumber
          disabled={!editable}
          min={1}
          max={100}
          value={Math.round((f.skew_alert_ratio ?? 0.05) * 100)}
          onChange={(v) => setF({ ...f, skew_alert_ratio: Number(v) / 100 })}
        />
        <span>%（当天至少 20 条）报警；最新备份超过</span>
        <InputNumber disabled={!editable} min={1} max={720} value={f.backup_stale_hours} onChange={(v) => setF({ ...f, backup_stale_hours: Number(v) })} />
        <span>小时算过期。</span>
        {editable && (
          <Button loading={save.isPending} onClick={() => save.mutate(undefined)}>
            保存
          </Button>
        )}
      </Space>
    </Card>
  )
}

/** M-11 数据质量（DAT-05，S9c spec §3）：每日覆盖率、质量问题、阈值。 */
export function QualityPage() {
  return (
    <Space direction='vertical' style={{ width: '100%' }}>
      <Daily />
      <Issues />
      <Thresholds />
    </Space>
  )
}
