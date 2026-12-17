import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, Dialog, Input, InputNumber, Select, Space, Switch, Table, Textarea, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { N_, t, useT } from '../../i18n'
import { yuan } from '../../money'
import { useWrite } from '../common'
import { shift, today } from '../ops/dates'
import { LimitedRangePicker } from '../../components/LimitedRangePicker'
import { useExternalMaxDays } from '../../limits'

type Group = Schemas['FactorGroup']
type Day = Schemas['ExternalDay']
type WeatherKind = Schemas['WeatherIn']['kind']

export const WEATHER: Record<string, string> = { SUNNY: N_('晴'), CLOUDY: N_('多云 / 阴'), RAIN: N_('雨'), SNOW: N_('雪'), OTHER: N_('其他') }
export const SCHOOL: Record<string, string> = { TERM: N_('上课'), EXAM: N_('考试周'), VACATION: N_('假期') }
const DAY_TYPE: Record<string, string> = { WORKDAY: N_('工作日'), WEEKEND: N_('周末'), HOLIDAY: N_('节假日') }
const RAIN: Record<string, string> = { YES: N_('有降水'), NO: N_('无降水') }
const SOURCE: Record<string, string> = { MANUAL: N_('手工'), IMPORT: N_('导入'), ADAPTER: N_('自动') }

const ratio = (n: number, d: number) => (d ? t('{{pct}}%（{{n}}/{{d}} 天）', { pct: ((n / d) * 100).toFixed(0), n, d }) : '—')

function GroupTable({ title, rows, names, missing }: { title: string; rows: Group[]; names: Record<string, string>; missing: string }) {
  const { t } = useT()
  return (
    <Card title={title} bordered size='small' style={{ minWidth: 320 }}>
      <Table
        rowKey='key'
        size='small'
        data={rows}
        columns={[
          { colKey: 'key', title: t('分组'), width: 110, cell: ({ row }) => (row.key === 'NONE' ? missing : t(names[row.key] ?? row.key)) },
          { colKey: 'days', title: t('天数'), width: 70 },
          { colKey: 'avg_visits', title: t('日均人次'), width: 90, cell: ({ row }) => (row.avg_visits == null ? '—' : row.avg_visits) },
          { colKey: 'avg_revenue_fen', title: t('日均收入'), width: 110, cell: ({ row }) => yuan(row.avg_revenue_fen) }
        ]}
      />
    </Card>
  )
}

interface WeatherForm {
  day: string
  kind: WeatherKind
  high?: number
  low?: number
  rain: boolean
}

/** 外部因素（DAT-09，S13d spec §4）：日子类型、校历、天气与到店人次、经营收入；缺失单独成组，只是相关不代表因果。 */
export function ExternalPage() {
  const { t } = useT()
  const maxDays = useExternalMaxDays()
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -29), today()])
  const [form, setForm] = useState<WeatherForm>()
  const [csv, setCsv] = useState<string>()
  const { data, error } = useQuery({
    queryKey: ['dat-external', range],
    queryFn: () => unwrap(api.GET('/api/v1/dat/external-report', { params: { query: { start: range[0], end: range[1] } } }))
  })
  const save = useWrite(
    (f: WeatherForm) =>
      unwrap(
        api.PUT('/api/v1/dat/weather/{day}', {
          params: { path: { day: f.day } },
          body: { kind: f.kind, temp_high: f.high ?? null, temp_low: f.low ?? null, precipitation: f.rain }
        })
      ),
    [['dat-external']]
  )
  const remove = useWrite((day: string) => unwrap(api.DELETE('/api/v1/dat/weather/{day}', { params: { path: { day } } })), [['dat-external']], t('已删除'))
  const doImport = useWrite((text: string) => unwrap(api.POST('/api/v1/dat/weather/import', { body: { csv: text } })), [['dat-external']], t('已导入'))

  const edit = (d: Day) =>
    setForm({
      day: d.day,
      kind: d.weather?.kind ?? 'SUNNY',
      high: d.weather?.temp_high ?? undefined,
      low: d.weather?.temp_low ?? undefined,
      rain: d.weather?.precipitation ?? false
    })

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <LimitedRangePicker value={range} onChange={setRange} maxDays={maxDays} />
        {/* i18n-exempt 与后端约定的 CSV 表头 */}
        <Button variant='outline' onClick={() => setCsv('日期,天气,最高,最低,降水\n')}>
          {t('导入天气')}
        </Button>
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      </Space>
      {data && (
        <>
          <Typography.Text>
            {t('营业天数 {{open}} · 天气覆盖 {{weather}} · 校历覆盖 {{school}}', {
              open: data.open_days,
              weather: ratio(data.weather_days, data.open_days),
              school: ratio(data.school_days, data.open_days)
            })}
          </Typography.Text>
          <Space style={{ width: '100%' }} align='start' breakLine>
            <GroupTable title={t('日子类型')} rows={data.by_day_type} names={DAY_TYPE} missing='—' />
            <GroupTable title={t('校历')} rows={data.by_school} names={SCHOOL} missing={t('未录入')} />
            <GroupTable title={t('天气')} rows={data.by_weather} names={WEATHER} missing={t('缺失')} />
            <GroupTable title={t('降水')} rows={data.by_precipitation} names={RAIN} missing={t('缺失')} />
          </Space>
          <Typography.Text theme='secondary'>
            {t('分组只算营业的日子；缺失的天单独成组，不当作 0。这里只是同时出现的关系，不代表因果，天数少时参考意义有限。节假日来自「规则配置中心 · 节假日」，校历在「规则配置中心 · 校历」维护。')}
          </Typography.Text>
          <Card title={t('每天明细')} bordered size='small'>
            <Table
              rowKey='day'
              size='small'
              data={[...data.days].reverse()}
              pagination={{ defaultPageSize: 31, total: data.days.length }}
              columns={[
                { colKey: 'day', title: t('营业日'), width: 110 },
                { colKey: 'day_type', title: t('日子'), width: 80, cell: ({ row }) => (row.open ? t(DAY_TYPE[row.day_type]) : t('{{type}}（不营业）', { type: t(DAY_TYPE[row.day_type]) })) },
                { colKey: 'school', title: t('校历'), width: 150, cell: ({ row }) => (row.school_kind ? `${t(SCHOOL[row.school_kind])} · ${row.school_name}` : t('未录入')) },
                {
                  colKey: 'weather',
                  title: t('天气'),
                  width: 220,
                  cell: ({ row }) =>
                    row.weather
                      ? t('{{desc}}（{{source}}）', {
                          desc: `${t(WEATHER[row.weather.kind])}${row.weather.temp_high != null ? ` ${row.weather.temp_low ?? '?'}~${row.weather.temp_high}℃` : ''}${row.weather.precipitation ? ` · ${t('有降水')}` : ''}`,
                          source: t(SOURCE[row.weather.source])
                        })
                      : t('缺失')
                },
                { colKey: 'visits', title: t('人次'), width: 70 },
                { colKey: 'revenue_fen', title: t('经营收入'), width: 110, cell: ({ row }) => yuan(row.revenue_fen) },
                {
                  colKey: 'op',
                  title: t('操作'),
                  width: 140,
                  cell: ({ row }) => (
                    <Space size={4}>
                      <Button variant='text' theme='primary' onClick={() => edit(row)}>
                        {row.weather ? t('改天气') : t('录天气')}
                      </Button>
                      {row.weather && (
                        <Button variant='text' theme='danger' onClick={() => remove.mutate(row.day)}>
                          {t('删除')}
                        </Button>
                      )}
                    </Space>
                  )
                }
              ]}
            />
          </Card>
        </>
      )}
      <Dialog
        visible={!!form}
        header={t('{{day}} 天气', { day: form?.day ?? '' })}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Select value={form.kind} options={Object.entries(WEATHER).map(([value, label]) => ({ value, label: t(label) }))} onChange={(v) => setForm({ ...form, kind: v as WeatherKind })} />
            <Space align='center'>
              <span>{t('最低')}</span>
              <InputNumber min={-50} max={60} suffix='℃' value={form.low} onChange={(v) => setForm({ ...form, low: v == null ? undefined : Number(v) })} />
              <span>{t('最高')}</span>
              <InputNumber min={-50} max={60} suffix='℃' value={form.high} onChange={(v) => setForm({ ...form, high: v == null ? undefined : Number(v) })} />
            </Space>
            <Space align='center'>
              <span>{t('有降水')}</span>
              <Switch value={form.rain} onChange={(v) => setForm({ ...form, rain: Boolean(v) })} />
            </Space>
          </Space>
        )}
      </Dialog>
      <Dialog
        visible={csv !== undefined}
        header={t('导入天气（CSV）')}
        width={560}
        confirmBtn={{ content: t('导入'), loading: doImport.isPending }}
        onClose={() => setCsv(undefined)}
        onConfirm={() => csv && doImport.mutate(csv, { onSuccess: () => setCsv(undefined) })}
      >
        <Space direction='vertical' style={{ width: '100%' }}>
          <Typography.Text theme='secondary'>{t('每行：日期, 天气（晴 / 多云 / 阴 / 雨 / 雪 / 其他）, 最高, 最低, 降水（是 / 否）。气温可空；最多 400 行；有错行时整批不导入。同一天已有的记录会被覆盖。')}</Typography.Text>
          <Textarea autosize={{ minRows: 8, maxRows: 16 }} value={csv} onChange={(v) => setCsv(String(v))} />
          {/* i18n-exempt 与后端约定的 CSV 示例 */}
          <Input readonly value={t('示例：{{example}}', { example: '2026-12-01,晴,12,3,否' })} />
        </Space>
      </Dialog>
    </Space>
  )
}
