import { useInfiniteQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, DateRangePicker, Input, Space, Table } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../api'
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

/** 门店本地日期 → UTC 时间（日期按 Asia/Shanghai 理解） */
const shanghai = (d: string, endOfDay = false) => new Date(`${d}T00:00:00+08:00`).getTime() + (endOfDay ? 86_400_000 : 0)

/** M-12 审计（PLT-01，S2-AC-10）：按操作人、对象、动作、时间筛选，按时间倒序翻页。 */
export function Audit() {
  const [draft, setDraft] = useState<Filters>(EMPTY)
  const [f, setF] = useState<Filters>(EMPTY)
  const q = useInfiniteQuery({
    queryKey: ['audit', f],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/v1/plt/audit', {
          params: {
            query: {
              actor_id: f.actor_id || undefined,
              target_type: f.target_type || undefined,
              target_id: f.target_id || undefined,
              action_prefix: f.action_prefix || undefined,
              since: f.range[0] ? new Date(shanghai(f.range[0])).toISOString() : undefined,
              until: f.range[1] ? new Date(shanghai(f.range[1], true)).toISOString() : undefined,
              limit: PAGE,
              before_id: pageParam
            }
          }
        })
      ),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1].id : undefined)
  })
  const rows = q.data?.pages.flat() ?? []
  const set = (patch: Partial<Filters>) => setDraft({ ...draft, ...patch })

  return (
    <Card title='M-12 审计'>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space breakLine>
          <Input label='操作人 ID：' value={draft.actor_id} onChange={(v) => set({ actor_id: String(v) })} />
          <Input label='对象类型：' placeholder='如 table、staff' value={draft.target_type} onChange={(v) => set({ target_type: String(v) })} />
          <Input label='对象 ID：' value={draft.target_id} onChange={(v) => set({ target_id: String(v) })} />
          <Input label='动作前缀：' placeholder='如 str.、iam.staff' value={draft.action_prefix} onChange={(v) => set({ action_prefix: String(v) })} />
          <DateRangePicker value={draft.range} onChange={(v) => set({ range: (v as string[]) ?? [] })} />
          <Button onClick={() => setF(draft)}>查询</Button>
          <Button variant='outline' onClick={() => (setDraft(EMPTY), setF(EMPTY))}>
            重置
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
            { colKey: 'occurred_at', title: '时间', width: 180, cell: ({ row }: { row: Entry }) => fmtTime(row.occurred_at) },
            { colKey: 'action', title: '动作' },
            { colKey: 'actor_id', title: '操作人', ellipsis: true },
            { colKey: 'target', title: '对象', ellipsis: true, cell: ({ row }: { row: Entry }) => `${row.target_type}:${row.target_id}` },
            { colKey: 'reason', title: '原因' }
          ]}
        />
        {q.hasNextPage && (
          <Button variant='outline' loading={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>
            加载更多
          </Button>
        )}
      </Space>
    </Card>
  )
}
