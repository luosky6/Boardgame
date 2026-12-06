import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, DateRangePicker, MessagePlugin, Radio, Space, Table, Typography } from 'tdesign-react'
import { api, errorText, unwrap, ApiError, type Schemas } from '../../api'
import { useSession } from '../../session'
import { fmtTime } from '../common'
import { shift, today } from '../ops/dates'

type ExportKind = 'seats' | 'orders' | 'placements' | 'events'
const KINDS: { value: ExportKind; label: string; hint: string }[] = [
  { value: 'seats', label: '玩家明细', hint: '营业日、桌号、开始、截止、时长、是否绑定' },
  { value: 'orders', label: '订单', hint: '订单号、来源、状态、金额（元）' },
  { value: 'placements', label: '在桌记录', hint: '作品、库存编号、开始、结束' },
  { value: 'events', label: '业务事件', hint: '事件类型、时间、内容（只含业务 ID）' }
]

const size = (n: number) => (n >= 1 << 20 ? `${(n / (1 << 20)).toFixed(1)} MB` : `${Math.ceil(n / 1024)} KB`)

/** 数据导出（DAT-06，S9c spec §4）：CSV，最长 31 天，不含个人资料，每次导出记入审计。 */
function Exports() {
  const [kind, setKind] = useState<ExportKind>('seats')
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const [busy, setBusy] = useState(false)
  const download = async () => {
    setBusy(true)
    try {
      const { data, error, response } = await api.GET('/api/v1/dat/exports/{kind}', {
        params: { path: { kind }, query: { start: range[0], end: range[1] } },
        parseAs: 'blob'
      })
      if (error !== undefined || !response.ok || !(data instanceof Blob)) {
        const body = (await response
          .clone()
          .json()
          .catch(() => ({}))) as { message?: string; code?: string }
        throw new ApiError(response.status, body.code ?? `HTTP_${response.status}`, body.message ?? `导出失败（${response.status}）`)
      }
      const url = URL.createObjectURL(data)
      const a = document.createElement('a')
      a.href = url
      a.download = `${kind}-${range[0]}-${range[1]}.csv`
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      MessagePlugin.error(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card title='数据导出' bordered>
      <Space direction='vertical'>
        <Radio.Group value={kind} onChange={(v) => setKind(v as ExportKind)} variant='default-filled'>
          {KINDS.map((k) => (
            <Radio.Button key={k.value} value={k.value}>
              {k.label}
            </Radio.Button>
          ))}
        </Radio.Group>
        <Typography.Text theme='secondary'>{KINDS.find((k) => k.value === kind)?.hint}</Typography.Text>
        <Space align='center'>
          <DateRangePicker value={range} onChange={(v) => v.length === 2 && setRange([String(v[0]), String(v[1])])} />
          <Button loading={busy} onClick={download}>
            导出 CSV
          </Button>
        </Space>
        <Typography.Text theme='secondary'>
          按营业日，最长 31 天；文件是 UTF-8 编码，Excel 可直接打开。不含昵称、手机号、会员编号等个人资料；每次导出都记入审计。
        </Typography.Text>
      </Space>
    </Card>
  )
}

/** 备份（DAT-06，S9c spec §5）：只显示备份目录里的文件；恢复只能在服务器上用脚本做。 */
function Backups() {
  const { data, error } = useQuery({ queryKey: ['dat-backups'], queryFn: () => unwrap(api.GET('/api/v1/dat/backups')) })
  const files: Schemas['BackupFile'][] = data?.files ?? []
  return (
    <Card title='数据库备份' bordered>
      <Space direction='vertical' style={{ width: '100%' }}>
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
        {data && !data.configured && <Typography.Text theme='warning'>未配置备份目录（本机开发环境用 make backup 手动备份）。</Typography.Text>}
        {data?.configured && (
          <Table
            rowKey='name'
            size='small'
            data={files}
            empty='还没有备份'
            columns={[
              { colKey: 'name', title: '文件' },
              { colKey: 'modified_at', title: '时间', width: 190, cell: ({ row }) => fmtTime(row.modified_at) },
              { colKey: 'size', title: '大小', width: 100, cell: ({ row }) => size(row.size) }
            ]}
          />
        )}
        <Typography.Text theme='secondary'>
          完整环境每天自动备份一次，保留最新 14 份（BACKUP_INTERVAL_HOURS、BACKUP_KEEP 可改）；超过 {data?.stale_hours ?? 36} 小时没有新备份会在 M-11
          数据质量里报警。恢复只能在服务器上做：恢复演练 make restore-drill（恢复到临时库并核验），覆盖正在用的库 scripts/restore.sh 备份文件
          --into-live。备份含个人资料，不要拷贝到不受控的地方。
        </Typography.Text>
      </Space>
    </Card>
  )
}

/** M-13 系统：数据导出、备份。 */
export function SystemPage() {
  const { can } = useSession()
  return (
    <Space direction='vertical' style={{ width: '100%' }}>
      {can('dat.export') ? <Exports /> : <Card bordered>没有数据导出权限</Card>}
      {can('dat.export') && <Backups />}
    </Space>
  )
}
