import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { DateRangePicker, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { shift, today } from './dates'

type Row = Schemas['WorkRow']
export const TICKET_TYPE: Record<string, string> = {
  CALL: '呼叫',
  CHECKOUT_HELP: '结账协助',
  ORDER: '点单',
  TEACH: '教学',
  RULES: '规则讲解',
  CLEAN: '清理',
  RESHELVE: '归位',
  REPAIR: '维修',
  OTHER: '其他'
}

/** M-09 员工 · 工作量（S8b spec §6，`iam.staff.manage`）：来自工单、检查清单、交接班，不做手工工时；最长 31 天。 */
export function WorkPanel() {
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const { data, error } = useQuery({
    queryKey: ['ops-work', range],
    queryFn: () => unwrap(api.GET('/api/v1/ops/work', { params: { query: { start: range[0], end: range[1] } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <DateRangePicker value={range} onChange={(v) => v.length === 2 && setRange([String(v[0]), String(v[1])])} />
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      </Space>
      <Table
        rowKey='staff_id'
        size='small'
        data={data?.rows ?? []}
        columns={[
          { colKey: 'staff_name', title: '员工', width: 120 },
          { colKey: 'tickets_done', title: '完成工单', width: 90 },
          {
            colKey: 'done_by_type',
            title: '按类型',
            cell: ({ row }: { row: Row }) =>
              Object.entries(row.done_by_type)
                .map(([k, n]) => `${TICKET_TYPE[k] ?? k} ${n}`)
                .join('、')
          },
          { colKey: 'avg_handle_minutes', title: '平均处理（分钟）', width: 130, cell: ({ row }: { row: Row }) => row.avg_handle_minutes ?? '—' },
          {
            colKey: 'teach',
            title: '教学（次 / 人 / 分钟）',
            width: 170,
            cell: ({ row }: { row: Row }) => `${row.teach_count} / ${row.teach_players} / ${row.teach_minutes}`
          },
          { colKey: 'teach_titles', title: '教过的作品', cell: ({ row }: { row: Row }) => row.teach_titles.map((t) => `${t.label}×${t.count}`).join('、') },
          { colKey: 'checklist_items', title: '检查勾选', width: 90 },
          { colKey: 'handover', title: '交班 / 接班', width: 100, cell: ({ row }: { row: Row }) => `${row.handovers_given} / ${row.handovers_taken}` }
        ]}
      />
      <Typography.Text theme='secondary'>教学不收费，只记工作量；处理时长 = 完成 − 领取。</Typography.Text>
    </Space>
  )
}
