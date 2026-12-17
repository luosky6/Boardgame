import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { tt, useT } from '../../i18n'
import { shift, today } from './dates'
import { LimitedRangePicker } from '../../components/LimitedRangePicker'
import { useWorkMaxDays } from '../../limits'
import { TICKET_TYPE } from '@boardgame/labels'

type Row = Schemas['WorkRow']
export { TICKET_TYPE } from '@boardgame/labels'

/** M-09 员工 · 工作量（S8b spec §6，`iam.staff.manage`）：来自工单、检查清单、交接班，不做手工工时；最长天数读 ops.settings.work_report_max_days。 */
export function WorkPanel() {
  const { t } = useT()
  const maxDays = useWorkMaxDays()
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const { data, error } = useQuery({
    queryKey: ['ops-work', range],
    queryFn: () => unwrap(api.GET('/api/v1/ops/work', { params: { query: { start: range[0], end: range[1] } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <LimitedRangePicker value={range} onChange={setRange} maxDays={maxDays} />
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      </Space>
      <Table
        rowKey='staff_id'
        size='small'
        data={data?.rows ?? []}
        columns={[
          { colKey: 'staff_name', title: t('员工'), width: 120, cell: ({ row }) => tt(row.staff_name) },
          { colKey: 'tickets_done', title: t('完成工单'), width: 90 },
          {
            colKey: 'done_by_type',
            title: t('按类型'),
            cell: ({ row }: { row: Row }) =>
              Object.entries(row.done_by_type)
                .map(([k, n]) => `${t(TICKET_TYPE[k] ?? k)} ${n}`)
                .join(t('、'))
          },
          { colKey: 'avg_handle_minutes', title: t('平均处理（分钟）'), width: 130, cell: ({ row }: { row: Row }) => row.avg_handle_minutes ?? '—' },
          {
            colKey: 'teach',
            title: t('教学（次 / 人 / 分钟）'),
            width: 170,
            cell: ({ row }: { row: Row }) => `${row.teach_count} / ${row.teach_players} / ${row.teach_minutes}`
          },
          { colKey: 'teach_titles', title: t('教过的作品'), cell: ({ row }: { row: Row }) => row.teach_titles.map((it) => `${tt(it.label)}×${it.count}`).join(t('、')) },
          { colKey: 'checklist_items', title: t('检查勾选'), width: 90 },
          { colKey: 'handover', title: t('交班 / 接班'), width: 100, cell: ({ row }: { row: Row }) => `${row.handovers_given} / ${row.handovers_taken}` }
        ]}
      />
      <Typography.Text theme='secondary'>{t('教学不收费，只记工作量；处理时长 = 完成 − 领取。')}</Typography.Text>
    </Space>
  )
}
