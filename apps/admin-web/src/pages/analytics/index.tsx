import { CrumbTabs } from '../../components/CrumbTabs'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Card, DateRangePicker, Space, Table, Tabs, Tag, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { N_, tt, useT } from '../../i18n'
import { shift, today } from '../ops/dates'
import { RegistrationsPage } from '../ops/Registrations'
import { ChannelsPage } from './Channels'
import { ExternalPage } from './External'
import { ForecastPage } from './Forecast'
import { OpsReport } from './Ops'
import { PaybackPage } from './Payback'

const APP: Record<string, string> = { 'miniapp-customer': N_('顾客端'), 'miniapp-staff': N_('店员端'), 'admin-web': N_('后台') }
const CATEGORY: Record<string, string> = { REVENUE: N_('营收'), TRAFFIC: N_('客流与桌位'), GAMES: N_('桌游'), LIVE: N_('实时'), QUALITY: N_('质量'), OPS: N_('运营'), MARKETING: N_('获客') }
const UNIT: Record<string, string> = { FEN: N_('金额'), COUNT: N_('数量'), RATIO: N_('比率'), MINUTES: N_('分钟'), HOURS: N_('小时') }

/** 埋点按事件、页面的次数（S9a spec §5.2）：只反映前端行为，不用来统计营收、人次。 */
function Analytics() {
  const { t } = useT()
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const { data, error } = useQuery({
    queryKey: ['dat-analytics', range],
    queryFn: () => unwrap(api.GET('/api/v1/dat/analytics', { params: { query: { start: range[0], end: range[1] } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <DateRangePicker value={range} onChange={(v) => v.length === 2 && setRange([String(v[0]), String(v[1])])} />
        {data && <Typography.Text>{t('共 {{n}} 次', { n: data.total_events })}</Typography.Text>}
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      </Space>
      <Table
        rowKey='key'
        size='small'
        data={(data?.rows ?? []).map((r) => ({ ...r, key: `${r.app}|${r.event_name}|${r.page_id}` }))}
        pagination={{ defaultPageSize: 20, total: data?.rows.length ?? 0 }}
        columns={[
          { colKey: 'app', title: t('端'), width: 100, cell: ({ row }) => t(APP[row.app] ?? row.app) },
          { colKey: 'event_name', title: t('事件'), width: 200 },
          { colKey: 'page_id', title: t('页面'), width: 120, cell: ({ row }) => row.page_id || '—' },
          { colKey: 'events', title: t('次数'), width: 100 },
          { colKey: 'clients', title: t('设备数'), width: 100 }
        ]}
      />
      <Typography.Text theme='secondary'>{t('设备数是每天不同设备数相加（跨天不去重）。事件定义见 docs/data/tracking.md；原始记录保留 13 个月，之后只保留按天汇总。')}</Typography.Text>
    </Space>
  )
}

/** 指标字典（DAT-04，S9a spec §3）：当前版本 + 历史版本，只读；口径变更走文档和版本号。 */
function Metrics() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['dat-metrics'], queryFn: () => unwrap(api.GET('/api/v1/dat/metrics')) })
  return (
    <Table
      style={{ paddingTop: 16 }}
      rowKey='key'
      size='small'
      data={(data ?? []).map((d) => ({ ...d, key: `${d.code}@${d.version}` }))}
      columns={[
        { colKey: 'category', title: t('分类'), width: 100, cell: ({ row }) => t(CATEGORY[row.category] ?? row.category) },
        { colKey: 'name', title: t('指标'), width: 140, cell: ({ row }) => tt(row.name) },
        { colKey: 'code', title: t('编号'), width: 170 },
        {
          colKey: 'version',
          title: t('版本'),
          width: 90,
          cell: ({ row }) => (
            <Space size={4}>
              v{row.version}
              {!row.current && <Tag size='small'>{t('已停用')}</Tag>}
            </Space>
          )
        },
        { colKey: 'unit', title: t('单位'), width: 70, cell: ({ row }) => t(UNIT[row.unit] ?? row.unit) },
        { colKey: 'definition', title: t('口径'), cell: ({ row }) => tt(row.definition) },
        { colKey: 'sources', title: t('来源'), width: 160, cell: ({ row }) => row.sources.join('、') },
        { colKey: 'effective_from', title: t('生效'), width: 110 }
      ]}
    />
  )
}

/** M-02 运营分析：运营报表、渠道（S13a）、登记（S8b）、埋点、指标字典（S9a）。 */
export function AnalyticsPage() {
  const { t } = useT()
  return (
    <Card title={t('运营分析')}>
      <CrumbTabs defaultValue='ops'>
        <Tabs.TabPanel value='ops' label={t('运营')} destroyOnHide>
          <OpsReport />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='channels' label={t('渠道')} destroyOnHide>
          <ChannelsPage />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='external' label={t('外部因素')} destroyOnHide>
          <ExternalPage />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='forecast' label={t('经营预测')} destroyOnHide>
          <ForecastPage />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='payback' label={t('桌游回本')} destroyOnHide>
          <PaybackPage />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='registrations' label={t('登记')}>
          <RegistrationsPage embedded />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='analytics' label={t('埋点')} destroyOnHide>
          <Analytics />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='metrics' label={t('指标字典')} destroyOnHide>
          <Metrics />
        </Tabs.TabPanel>
      </CrumbTabs>
    </Card>
  )
}
