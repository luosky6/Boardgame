import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { Button, Card, Descriptions, Dialog, Input, MessagePlugin, Radio, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, errorText, unwrap, ApiError, type Schemas } from '../../api'
import { useSession } from '../../session'
import { fmtYmdHm, N_, tt, useT } from '../../i18n'
import { shift, today } from '../ops/dates'
import { LimitedRangePicker } from '../../components/LimitedRangePicker'
import { useDatRangeMaxDays } from '../../limits'

type ExportKind = 'seats' | 'orders' | 'placements' | 'events'
const KINDS: { value: ExportKind; label: string; hint: string }[] = [
  { value: 'seats', label: N_('玩家明细'), hint: N_('营业日、桌号、开始、截止、时长、是否绑定') },
  { value: 'orders', label: N_('订单'), hint: N_('订单号、来源、状态、金额（元）') },
  { value: 'placements', label: N_('在桌记录'), hint: N_('作品、库存编号、开始、结束') },
  { value: 'events', label: N_('业务事件'), hint: N_('事件类型、时间、内容（只含业务 ID）') }
]

const size = (n: number) => (n >= 1 << 20 ? `${(n / (1 << 20)).toFixed(1)} MB` : `${Math.ceil(n / 1024)} KB`)

/** 数据导出（DAT-06，S9c spec §4）：CSV，最长天数由数据设置决定（range_max_days），不含个人资料，每次导出记入审计。 */
function Exports() {
  const { t } = useT()
  const [kind, setKind] = useState<ExportKind>('seats')
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const [busy, setBusy] = useState(false)
  const maxDays = useDatRangeMaxDays()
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
        throw new ApiError(response.status, body.code ?? `HTTP_${response.status}`, body.message ?? t('导出失败（{{status}}）', { status: response.status }))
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
    <Card title={t('数据导出')} bordered>
      <Space direction='vertical'>
        <Radio.Group value={kind} onChange={(v) => setKind(v as ExportKind)} variant='default-filled'>
          {KINDS.map((k) => (
            <Radio.Button key={k.value} value={k.value}>
              {t(k.label)}
            </Radio.Button>
          ))}
        </Radio.Group>
        <Typography.Text theme='secondary'>{t(KINDS.find((k) => k.value === kind)?.hint ?? '')}</Typography.Text>
        <Space align='center'>
          <LimitedRangePicker value={range} onChange={setRange} maxDays={maxDays} />
          <Button loading={busy} onClick={download}>
            {t('导出 CSV')}
          </Button>
        </Space>
        <Typography.Text theme='secondary'>
          {maxDays
            ? t('按营业日，最长 {{count}} 天；文件是 UTF-8 编码，Excel 可直接打开。不含昵称、手机号、会员编号等个人资料；每次导出都记入审计。', { count: maxDays })
            : t('按营业日；文件是 UTF-8 编码，Excel 可直接打开。不含昵称、手机号、会员编号等个人资料；每次导出都记入审计。')}
        </Typography.Text>
      </Space>
    </Card>
  )
}

/** 备份（DAT-06，S9c spec §5）：只显示备份目录里的文件；恢复只能在服务器上用脚本做。 */
function Backups() {
  const { t } = useT()
  const { data, error } = useQuery({ queryKey: ['dat-backups'], queryFn: () => unwrap(api.GET('/api/v1/dat/backups')) })
  const files: Schemas['BackupFile'][] = data?.files ?? []
  return (
    <Card title={t('数据库备份')} bordered>
      <Space direction='vertical' style={{ width: '100%' }}>
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
        {data && !data.configured && <Typography.Text theme='warning'>{t('未配置备份目录（本机开发环境用 make backup 手动备份）。')}</Typography.Text>}
        {data?.configured && (
          <Table
            rowKey='name'
            size='small'
            data={files}
            empty={t('还没有备份')}
            columns={[
              { colKey: 'name', title: t('文件') },
              { colKey: 'modified_at', title: t('时间'), width: 190, cell: ({ row }) => fmtYmdHm(row.modified_at) },
              { colKey: 'size', title: t('大小'), width: 100, cell: ({ row }) => size(row.size) }
            ]}
          />
        )}
        <Typography.Text theme='secondary'>
          {t('完整环境每天自动备份一次，保留最新 14 份（BACKUP_INTERVAL_HOURS、BACKUP_KEEP 可改）；超过 {{hours}} 小时没有新备份会在 M-11 数据质量里报警。恢复只能在服务器上做：恢复演练 make restore-drill（恢复到临时库并核验），覆盖正在用的库 scripts/restore.sh 备份文件 --into-live。备份含个人资料，不要拷贝到不受控的地方。', { hours: data?.stale_hours ?? 36 })}
        </Typography.Text>
      </Space>
    </Card>
  )
}

/** 系统状态（S10b，PLT-04）：运行环境、适配器、迁移版本、定时任务、事件投递积压；可把失败事件重新投递。 */
function Status() {
  const { t } = useT()
  const qc = useQueryClient()
  const { data, error, refetch, isFetching } = useQuery({ queryKey: ['plt-system'], queryFn: () => unwrap(api.GET('/api/v1/plt/system')), refetchInterval: 60_000 })
  const [retrying, setRetrying] = useState(false)
  const [reason, setReason] = useState('')
  const retry = async () => {
    try {
      const out = await unwrap(api.POST('/api/v1/plt/system/events/retry', { body: { reason } }))
      MessagePlugin.success(t('已重新投递 {{n}} 条', { n: out.events }))
      setRetrying(false)
      setReason('')
      qc.invalidateQueries({ queryKey: ['plt-system'] })
    } catch (e) {
      MessagePlugin.error(errorText(e))
    }
  }
  return (
    <Card
      title={t('系统状态')}
      bordered
      actions={
        <Button size='small' variant='outline' loading={isFetching} onClick={() => refetch()}>
          {t('刷新')}
        </Button>
      }
    >
      {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      {data && (
        <Space direction='vertical' style={{ width: '100%' }}>
          <Descriptions
            column={3}
            items={[
              { label: t('运行环境'), content: data.app_env },
              { label: t('数据库迁移'), content: data.migration ?? '—' },
              { label: t('服务器时间'), content: fmtYmdHm(data.server_time) },
              ...data.adapters.map((a) => ({
                label: tt(a.label),
                content: (
                  <Tag theme={a.impl === 'mock' ? 'warning' : 'success'} variant='light'>
                    {a.impl === 'mock' ? t('模拟实现') : a.impl}
                  </Tag>
                )
              }))
            ]}
          />
          <Space align='center'>
            <Typography.Text>
              {t('事件投递：待投递 {{pending}} 条', { pending: data.outbox.pending })}
              {data.outbox.oldest_pending_at ? t('（最早 {{time}}）', { time: fmtYmdHm(data.outbox.oldest_pending_at) }) : ''}
              {t('，已放弃 {{failed}} 条', { failed: data.outbox.failed })}
            </Typography.Text>
            {data.outbox.failed > 0 && (
              <Button size='small' theme='warning' variant='outline' onClick={() => setRetrying(true)}>
                {t('重新投递已放弃的事件')}
              </Button>
            )}
          </Space>
          <Table
            rowKey='name'
            size='small'
            data={data.jobs}
            columns={[
              { colKey: 'name', title: t('定时任务') },
              { colKey: 'every_seconds', title: t('周期'), width: 100, cell: ({ row }) => (row.every_seconds ? (row.every_seconds >= 3600 ? t('{{n}} 小时', { n: row.every_seconds / 3600 }) : t('{{n}} 分钟', { n: row.every_seconds / 60 })) : t('已停用')) },
              { colKey: 'last_started_at', title: t('上次开始'), width: 190, cell: ({ row }) => (row.last_started_at ? fmtYmdHm(row.last_started_at) : t('未运行')) },
              { colKey: 'last_finished_at', title: t('上次结束'), width: 190, cell: ({ row }) => (row.last_finished_at ? fmtYmdHm(row.last_finished_at) : '—') },
              {
                colKey: 'failed',
                title: t('结果'),
                width: 90,
                cell: ({ row }) =>
                  row.failed ? (
                    <Tag theme='danger' variant='light'>
                      {t('报错')}
                    </Tag>
                  ) : row.last_finished_at ? (
                    <Tag theme='success' variant='light'>
                      {t('正常')}
                    </Tag>
                  ) : (
                    '—'
                  )
              }
            ]}
          />
          <Typography.Text theme='secondary'>{t('错误详情只在服务器日志里查看（不在页面上显示，避免泄露数据）。')}</Typography.Text>
        </Space>
      )}
      <Dialog header={t('重新投递已放弃的事件')} visible={retrying} onClose={() => setRetrying(false)} onConfirm={retry} confirmBtn={{ content: t('重新投递'), disabled: !reason.trim() }}>
        <Space direction='vertical' style={{ width: '100%' }}>
          <Typography.Text>{t('已经成功的订阅者不会重复执行。请先确认导致失败的问题已经修好。')}</Typography.Text>
          <Input placeholder={t('原因（必填，记入审计）')} maxlength={200} value={reason} onChange={(v) => setReason(String(v))} />
        </Space>
      </Dialog>
    </Card>
  )
}

/** 各项设置的入口：设置仍在所属页面（S10b §6）。 */
function SettingLinks() {
  const { t } = useT()
  return (
    <Card title={t('设置入口')} bordered>
      <Space>
        <Link to='/store'>{t('门店信息、营业时间、地图（M-04）')}</Link>
        <Link to='/rules'>{t('价格、会员、活动与规则（M-06）')}</Link>
        <Link to='/data-quality'>{t('数据质量阈值（M-11）')}</Link>
        <Link to='/staff'>{t('员工与权限（M-09）')}</Link>
      </Space>
    </Card>
  )
}

/** M-13 系统：系统状态、设置入口、数据导出、备份。 */
export function SystemPage() {
  const { t } = useT()
  const { can } = useSession()
  return (
    <Space direction='vertical' style={{ width: '100%' }}>
      {can('plt.config.manage') && <Status />}
      <SettingLinks />
      {can('dat.export') ? <Exports /> : <Card bordered>{t('没有数据导出权限')}</Card>}
      {can('dat.export') && <Backups />}
    </Space>
  )
}
