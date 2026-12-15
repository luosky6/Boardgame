import { useInfiniteQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Button, Card, DateRangePicker, Input, MessagePlugin, Select, Space, Table } from 'tdesign-react'
import { api, errorText, unwrap, ApiError, type Schemas } from '../api'
import { N_, tt, useT } from '../i18n'
import { fmtTime } from './common'

type Entry = Schemas['AuditEntry']
interface Filters {
  actor_id: string
  target_type: string
  target_id: string
  action_prefix: string
  range: string[]
}
const EMPTY: Filters = { actor_id: '', target_type: '', target_id: '', action_prefix: '', range: [] }
const PAGE = 50
const MODULES: [string, string][] = [
  ['iam.', N_('身份与员工')],
  ['str.', N_('门店')],
  ['ses.', N_('桌位会话')],
  ['gam.', N_('桌游')],
  ['txn.', N_('交易')],
  ['mbr.', N_('会员')],
  ['rsv.', N_('预约拼团')],
  ['ops.', N_('运营')],
  ['dat.', N_('数据')],
  ['plt.', N_('平台')]
]

/** 门店本地日期 → UTC 时间（日期按 Asia/Shanghai 理解） */
const shanghai = (d: string, endOfDay = false) => new Date(`${d}T00:00:00+08:00`).getTime() + (endOfDay ? 86_400_000 : 0)

const query = (f: Filters) => ({
  actor_id: f.actor_id || undefined,
  target_type: f.target_type || undefined,
  target_id: f.target_id || undefined,
  action_prefix: f.action_prefix || undefined,
  since: f.range[0] ? new Date(shanghai(f.range[0])).toISOString() : undefined,
  until: f.range[1] ? new Date(shanghai(f.range[1], true)).toISOString() : undefined
})

/**
 * M-12 审计（PLT-01，S2-AC-10；S10b）：按员工、模块、对象、时间筛选，按时间倒序翻页；操作人显示员工姓名。
 * 导出 CSV 最多 5000 行，不含变更前后内容，导出本身也记审计。
 */
export function Audit() {
  const { t } = useT()
  const [draft, setDraft] = useState<Filters>(EMPTY)
  const [f, setF] = useState<Filters>(EMPTY)
  const q = useInfiniteQuery({
    queryKey: ['audit', f],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/v1/plt/audit', {
          params: { query: { ...query(f), limit: PAGE, before_id: pageParam } }
        })
      ),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1].id : undefined)
  })
  const rows = q.data?.pages.flat() ?? []
  const set = (patch: Partial<Filters>) => setDraft({ ...draft, ...patch })
  // 员工姓名：actor_id 是用户 ID；查不到（系统、已删除的员工）时显示原值
  const { data: staff = [] } = useQuery({ queryKey: ['staff'], queryFn: () => unwrap(api.GET('/api/v1/iam/staff')), retry: false })
  const names = new Map(staff.map((m) => [m.user.id, tt(m.display_name)]))
  const who = (id: string) => names.get(id) ?? id
  const [exporting, setExporting] = useState(false)
  const exportCsv = async () => {
    setExporting(true)
    try {
      const { data, error, response } = await api.GET('/api/v1/plt/audit/export', { params: { query: query(f) }, parseAs: 'blob' })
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
      a.download = 'audit.csv'
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      MessagePlugin.error(errorText(e))
    } finally {
      setExporting(false)
    }
  }

  return (
    <Card title={t('审计')}>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space breakLine>
          <Select
            style={{ width: 200 }}
            label={t('操作人：')}
            clearable
            filterable
            creatable
            placeholder={t('员工或用户 ID')}
            value={draft.actor_id || undefined}
            options={staff.map((m) => ({ label: tt(m.display_name), value: m.user.id }))}
            onChange={(v) => set({ actor_id: v ? String(v) : '' })}
          />
          <Select
            style={{ width: 200 }}
            label={t('模块：')}
            clearable
            value={MODULES.some(([p]) => p === draft.action_prefix) ? draft.action_prefix : undefined}
            options={MODULES.map(([value, label]) => ({ label: t(label), value }))}
            onChange={(v) => set({ action_prefix: v ? String(v) : '' })}
          />
          <Input label={t('对象类型：')} placeholder={t('如 table、staff')} value={draft.target_type} onChange={(v) => set({ target_type: String(v) })} />
          <Input label={t('对象 ID：')} value={draft.target_id} onChange={(v) => set({ target_id: String(v) })} />
          <Input label={t('动作前缀：')} placeholder={t('如 str.table、iam.staff')} value={draft.action_prefix} onChange={(v) => set({ action_prefix: String(v) })} />
          <DateRangePicker value={draft.range} onChange={(v) => set({ range: (v as string[]) ?? [] })} />
          <Button onClick={() => setF(draft)}>{t('查询')}</Button>
          <Button variant='outline' onClick={() => (setDraft(EMPTY), setF(EMPTY))}>
            {t('重置')}
          </Button>
          <Button variant='outline' loading={exporting} onClick={exportCsv}>
            {t('导出 CSV')}
          </Button>
        </Space>
        <Table
          rowKey='id'
          loading={q.isPending}
          data={rows}
          expandedRow={({ row }: { row: Entry }) => (
            <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>
              {JSON.stringify({ before: row.before, after: row.after, request_id: row.request_id }, null, 2)}
            </pre>
          )}
          columns={[
            { colKey: 'occurred_at', title: t('时间'), width: 180, cell: ({ row }: { row: Entry }) => fmtTime(row.occurred_at) },
            { colKey: 'action', title: t('动作') },
            { colKey: 'actor_id', title: t('操作人'), ellipsis: true, cell: ({ row }: { row: Entry }) => (row.actor_type === 'USER' ? who(row.actor_id) : `${row.actor_type}:${row.actor_id}`) },
            { colKey: 'target', title: t('对象'), ellipsis: true, cell: ({ row }: { row: Entry }) => `${row.target_type}:${row.target_id}` },
            { colKey: 'reason', title: t('原因'), cell: ({ row }: { row: Entry }) => tt(row.reason) }
          ]}
        />
        {q.hasNextPage && (
          <Button variant='outline' loading={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>
            {t('加载更多')}
          </Button>
        )}
      </Space>
    </Card>
  )
}
