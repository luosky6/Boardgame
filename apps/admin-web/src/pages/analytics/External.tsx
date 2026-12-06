import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, DateRangePicker, Dialog, Input, InputNumber, Select, Space, Switch, Table, Textarea, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { yuan } from '../../money'
import { useWrite } from '../common'
import { shift, today } from '../ops/dates'

type Group = Schemas['FactorGroup']
type Day = Schemas['ExternalDay']
type WeatherKind = Schemas['WeatherIn']['kind']

export const WEATHER: Record<string, string> = { SUNNY: '晴', CLOUDY: '多云 / 阴', RAIN: '雨', SNOW: '雪', OTHER: '其他' }
export const SCHOOL: Record<string, string> = { TERM: '上课', EXAM: '考试周', VACATION: '假期' }
const DAY_TYPE: Record<string, string> = { WORKDAY: '工作日', WEEKEND: '周末', HOLIDAY: '节假日' }
const RAIN: Record<string, string> = { YES: '有降水', NO: '无降水' }
const SOURCE: Record<string, string> = { MANUAL: '手工', IMPORT: '导入', ADAPTER: '自动' }

const ratio = (n: number, d: number) => (d ? `${((n / d) * 100).toFixed(0)}%（${n}/${d} 天）` : '—')

function GroupTable({ title, rows, names, missing }: { title: string; rows: Group[]; names: Record<string, string>; missing: string }) {
  return (
    <Card title={title} bordered size='small' style={{ minWidth: 320 }}>
      <Table
        rowKey='key'
        size='small'
        data={rows}
        columns={[
          { colKey: 'key', title: '分组', width: 110, cell: ({ row }) => (row.key === 'NONE' ? missing : (names[row.key] ?? row.key)) },
          { colKey: 'days', title: '天数', width: 70 },
          { colKey: 'avg_visits', title: '日均人次', width: 90, cell: ({ row }) => (row.avg_visits == null ? '—' : row.avg_visits) },
          { colKey: 'avg_revenue_fen', title: '日均收入', width: 110, cell: ({ row }) => yuan(row.avg_revenue_fen) }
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
  const remove = useWrite((day: string) => unwrap(api.DELETE('/api/v1/dat/weather/{day}', { params: { path: { day } } })), [['dat-external']], '已删除')
  const doImport = useWrite((text: string) => unwrap(api.POST('/api/v1/dat/weather/import', { body: { csv: text } })), [['dat-external']], '已导入')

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
        <DateRangePicker value={range} onChange={(v) => v.length === 2 && setRange([String(v[0]), String(v[1])])} />
        <Button variant='outline' onClick={() => setCsv('日期,天气,最高,最低,降水\n')}>
          导入天气
        </Button>
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      </Space>
      {data && (
        <>
          <Typography.Text>
            营业 {data.open_days} 天 · 天气覆盖 {ratio(data.weather_days, data.open_days)} · 校历覆盖 {ratio(data.school_days, data.open_days)}
          </Typography.Text>
          <Space style={{ width: '100%' }} align='start' breakLine>
            <GroupTable title='日子类型' rows={data.by_day_type} names={DAY_TYPE} missing='—' />
            <GroupTable title='校历' rows={data.by_school} names={SCHOOL} missing='未录入' />
            <GroupTable title='天气' rows={data.by_weather} names={WEATHER} missing='缺失' />
            <GroupTable title='降水' rows={data.by_precipitation} names={RAIN} missing='缺失' />
          </Space>
          <Typography.Text theme='secondary'>
            分组只算营业的日子；缺失的天单独成组，不当作 0。这里只是同时出现的关系，不代表因果，天数少时参考意义有限。节假日来自「规则配置中心 · 节假日」，校历在「规则配置中心 · 校历」维护。
          </Typography.Text>
          <Card title='每天明细' bordered size='small'>
            <Table
              rowKey='day'
              size='small'
              data={[...data.days].reverse()}
              pagination={{ defaultPageSize: 31, total: data.days.length }}
              columns={[
                { colKey: 'day', title: '营业日', width: 110 },
                { colKey: 'day_type', title: '日子', width: 80, cell: ({ row }) => (row.open ? DAY_TYPE[row.day_type] : `${DAY_TYPE[row.day_type]}（不营业）`) },
                { colKey: 'school', title: '校历', width: 150, cell: ({ row }) => (row.school_kind ? `${SCHOOL[row.school_kind]} · ${row.school_name}` : '未录入') },
                {
                  colKey: 'weather',
                  title: '天气',
                  width: 220,
                  cell: ({ row }) =>
                    row.weather
                      ? `${WEATHER[row.weather.kind]}${row.weather.temp_high != null ? ` ${row.weather.temp_low ?? '?'}~${row.weather.temp_high}℃` : ''}${row.weather.precipitation ? ' · 有降水' : ''}（${SOURCE[row.weather.source]}）`
                      : '缺失'
                },
                { colKey: 'visits', title: '人次', width: 70 },
                { colKey: 'revenue_fen', title: '经营收入', width: 110, cell: ({ row }) => yuan(row.revenue_fen) },
                {
                  colKey: 'op',
                  title: '操作',
                  width: 140,
                  cell: ({ row }) => (
                    <Space size={4}>
                      <Button variant='text' theme='primary' onClick={() => edit(row)}>
                        {row.weather ? '改天气' : '录天气'}
                      </Button>
                      {row.weather && (
                        <Button variant='text' theme='danger' onClick={() => remove.mutate(row.day)}>
                          删除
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
        header={`${form?.day ?? ''} 天气`}
        confirmBtn={{ content: '保存', loading: save.isPending }}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Select value={form.kind} options={Object.entries(WEATHER).map(([value, label]) => ({ value, label }))} onChange={(v) => setForm({ ...form, kind: v as WeatherKind })} />
            <Space align='center'>
              <span>最低</span>
              <InputNumber min={-50} max={60} suffix='℃' value={form.low} onChange={(v) => setForm({ ...form, low: v == null ? undefined : Number(v) })} />
              <span>最高</span>
              <InputNumber min={-50} max={60} suffix='℃' value={form.high} onChange={(v) => setForm({ ...form, high: v == null ? undefined : Number(v) })} />
            </Space>
            <Space align='center'>
              <span>有降水</span>
              <Switch value={form.rain} onChange={(v) => setForm({ ...form, rain: Boolean(v) })} />
            </Space>
          </Space>
        )}
      </Dialog>
      <Dialog
        visible={csv !== undefined}
        header='导入天气（CSV）'
        width={560}
        confirmBtn={{ content: '导入', loading: doImport.isPending }}
        onClose={() => setCsv(undefined)}
        onConfirm={() => csv && doImport.mutate(csv, { onSuccess: () => setCsv(undefined) })}
      >
        <Space direction='vertical' style={{ width: '100%' }}>
          <Typography.Text theme='secondary'>每行：日期, 天气（晴 / 多云 / 阴 / 雨 / 雪 / 其他）, 最高, 最低, 降水（是 / 否）。气温可空；最多 400 行；有错行时整批不导入。同一天已有的记录会被覆盖。</Typography.Text>
          <Textarea autosize={{ minRows: 8, maxRows: 16 }} value={csv} onChange={(v) => setCsv(String(v))} />
          <Input readonly value='示例：2026-12-01,晴,12,3,否' />
        </Space>
      </Dialog>
    </Space>
  )
}
