import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Card, Col, DateRangePicker, Row, Space, Statistic, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fmtYmdHm, tt, useT } from '../../i18n'
import { shift, today } from './dates'
import { UNMET_KIND } from '@boardgame/labels'

type Reg = Schemas['RegistrationOut']
const UNMET = UNMET_KIND

function Counts({ title, rows }: { title: string; rows: Schemas['CountRow'][] }) {
  const { t } = useT()
  return (
    <Card title={title} size='small' bordered>
      {rows.length === 0 && <Typography.Text theme='secondary'>{t('没有')}</Typography.Text>}
      {rows.map((r) => (
        <div key={r.key}>
          {tt(r.label)}：{r.count}
        </div>
      ))}
    </Card>
  )
}

/** M-02 运营分析 · 登记（S8b spec §5，`dat.report.view`）：未满足需求、流失原因的列表与计数；最长 92 天。 */
export function RegistrationsPage({ embedded = false }: { embedded?: boolean }) {
  const { t } = useT()
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -29), today()])
  const { data, error } = useQuery({
    queryKey: ['ops-registrations', range],
    queryFn: () => unwrap(api.GET('/api/v1/ops/registrations/summary', { params: { query: { start: range[0], end: range[1] } } }))
  })
  return (
    <Card title={embedded ? undefined : t('运营分析 · 登记')} bordered={!embedded} style={embedded ? { paddingTop: 8 } : undefined}>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space align='center'>
          <DateRangePicker value={range} onChange={(v) => v.length === 2 && setRange([String(v[0]), String(v[1])])} />
          {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
        </Space>
        {data && (
          <Row gutter={16}>
            <Col span={3}>
              <Statistic title={t('满桌被拒人数')} value={data.table_full_people} />
            </Col>
            <Col span={3}>
              <Counts title={t('未满足需求')} rows={data.unmet_by_kind} />
            </Col>
            <Col span={3}>
              <Counts title={t('想玩但没有的桌游')} rows={data.unmet_by_title} />
            </Col>
            <Col span={3}>
              <Counts title={t('流失原因')} rows={data.churn_by_reason} />
            </Col>
          </Row>
        )}
        <Table
          rowKey='id'
          size='small'
          data={data?.rows ?? []}
          pagination={{ defaultPageSize: 20, total: data?.rows.length ?? 0 }}
          columns={[
            { colKey: 'created_at', title: t('时间'), width: 170, cell: ({ row }: { row: Reg }) => fmtYmdHm(row.created_at) },
            {
              colKey: 'kind',
              title: t('类型'),
              width: 140,
              cell: ({ row }: { row: Reg }) => (row.kind === 'CHURN' ? t('流失：{{reason}}', { reason: row.sub_kind }) : t(UNMET[row.sub_kind]))
            },
            {
              colKey: 'detail',
              title: t('内容'),
              cell: ({ row }: { row: Reg }) => [row.party_size ? t('{{count}} 人', { count: row.party_size }) : '', row.title_name ?? '', row.note ?? ''].filter(Boolean).join(' · ')
            },
            {
              colKey: 'source',
              title: t('来源'),
              width: 140,
              cell: ({ row }: { row: Reg }) => (row.source === 'USER' ? t('顾客点“想玩”') : (row.staff_name ? tt(row.staff_name) : t('店员')))
            }
          ]}
        />
        <Typography.Text theme='secondary'>{t('流失原因只由店员登记，不关联顾客；顾客点“想玩”只在没有在架库存时记录，同一天同一款只记一次。')}</Typography.Text>
      </Space>
    </Card>
  )
}
