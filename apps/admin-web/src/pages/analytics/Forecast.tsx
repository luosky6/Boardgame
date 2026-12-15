import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Card, InputNumber, Radio, Space, Switch, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fmtDateWeek, N_, useT } from '../../i18n'
import { yuan } from '../../money'
import { useSession } from '../../session'
import { useWrite } from '../common'
import { useDatRangeMaxDays } from '../../limits'
import { SCHOOL, WEATHER } from './External'

type Settings = Schemas['DatSettings']
type Day = Schemas['ForecastDay']

const DAY_TYPE: Record<string, string> = { WORKDAY: N_('工作日'), WEEKEND: N_('周末'), HOLIDAY: N_('节假日') }
const BASIS: Record<string, string> = {
  SAME_WEEKDAY: N_('同类型同星期'),
  SAME_TYPE: N_('同类型'),
  TYPE_ONLY: N_('同类型（不分校历）'),
  INSUFFICIENT: N_('数据不足')
}
const factor = (f: number | null | undefined) => (f == null ? '—' : `×${f.toFixed(2)}`)

/** 横向条：长度按本表最大值归一，只做相对比较 */
function Bar({ value, max }: { value: number | null | undefined; max: number }) {
  if (value == null || !max) return null
  return (
    <div style={{ height: 6, borderRadius: 3, background: 'var(--td-bg-color-component)', marginTop: 4 }}>
      <div style={{ width: `${(value / max) * 100}%`, height: '100%', borderRadius: 3, background: 'var(--td-brand-color)' }} />
    </div>
  )
}

/** 参数（forecast.md §3，◐ 可配置占位）：和数据质量阈值同一组数据设置，版本化保存、审计 */
function Params() {
  const { t } = useT()
  const { can } = useSession()
  const { data } = useQuery({ queryKey: ['dat-settings'], queryFn: () => unwrap(api.GET('/api/v1/dat/settings')) })
  const [f, setF] = useState<Settings>()
  useEffect(() => {
    if (data) setF(data)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/dat/settings', { body: f! })), [['dat-settings'], ['dat-forecast']])
  if (!f) return null
  const editable = can('plt.config.manage')
  return (
    <Card title={t('预测参数')} bordered size='small'>
      <Space align='center' breakLine>
        <span>{t('回看')}</span>
        <InputNumber disabled={!editable} min={2} max={26} value={f.forecast_weeks} onChange={(v) => setF({ ...f, forecast_weeks: Number(v) })} />
        <span>{t('周；每档至少')}</span>
        <InputNumber disabled={!editable} min={1} max={10} value={f.forecast_min_samples} onChange={(v) => setF({ ...f, forecast_min_samples: Number(v) })} />
        <span>{t('天；天气修正')}</span>
        <Switch disabled={!editable} value={f.forecast_weather} onChange={(v) => setF({ ...f, forecast_weather: Boolean(v) })} />
        <span>{t('同天气至少')}</span>
        <InputNumber
          disabled={!editable}
          min={2}
          max={30}
          value={f.forecast_weather_min_days}
          onChange={(v) => setF({ ...f, forecast_weather_min_days: Number(v) })}
        />
        <span>{t('天，修正上限 ±')}</span>
        <InputNumber
          disabled={!editable}
          min={0}
          max={50}
          value={Math.round((f.forecast_weather_cap ?? 0.3) * 100)}
          onChange={(v) => setF({ ...f, forecast_weather_cap: Number(v) / 100 })}
        />
        <span>%</span>
        {editable && (
          <Button loading={save.isPending} onClick={() => save.mutate(undefined)}>
            {t('保存')}
          </Button>
        )}
      </Space>
    </Card>
  )
}

/** 经营预测（DAT-10，S15 spec；规则 docs/data/forecast.md）：未来每天的人次、经营收入，仅供参考 */
export function ForecastPage() {
  const { t } = useT()
  const maxDays = useDatRangeMaxDays()
  const [picked, setDays] = useState(14)
  const days = maxDays ? Math.min(picked, maxDays) : picked
  // 7 / 14 天，加上规则配置的最长天数（dat.settings.range_max_days）
  const choices = maxDays ? [...new Set([7, 14, maxDays].filter((d) => d <= maxDays))].sort((x, y) => x - y) : [7, 14]
  const { data, error } = useQuery({
    queryKey: ['dat-forecast', days],
    queryFn: () => unwrap(api.GET('/api/v1/dat/forecast', { params: { query: { days } } }))
  })
  const rows = data?.days ?? []
  const maxV = Math.max(0, ...rows.map((r) => r.visits ?? 0))
  const maxR = Math.max(0, ...rows.map((r) => r.revenue_fen ?? 0))
  const range = (v: number | null | undefined, mae: number | null | undefined, fmt: (n: number) => string) =>
    v == null ? '—' : mae == null ? fmt(v) : `${fmt(v)}（${fmt(Math.max(0, v - mae))} ~ ${fmt(v + mae)}）`
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center' breakLine>
        <Radio.Group variant='default-filled' value={days} onChange={(v) => setDays(Number(v))}>
          {choices.map((d) => (
            <Radio.Button key={d} value={d}>
              {t('{{count}} 天', { count: d })}
            </Radio.Button>
          ))}
        </Radio.Group>
        {data && (
          <Typography.Text theme='secondary'>
            {t('回看 {{weeks}}（{{days}}）· 天气修正{{state}}', { weeks: t('{{weeks}} 周', { weeks: data.weeks }), days: t('{{days}} 个营业日', { days: data.history_days }), state: data.weather ? t('开') : t('关') })} ·{' '}
            {data.mae_visits == null
              ? t('回测样本不足（{{n}} 天）', { n: data.backtest_days })
              : t('近 28 天回测 {{n}} 天：人次平均误差 ±{{visits}}，收入平均误差 ±{{revenue}}', { n: data.backtest_days, visits: data.mae_visits, revenue: yuan(data.mae_revenue_fen ?? 0) })}
          </Typography.Text>
        )}
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      </Space>
      <Table
        rowKey='day'
        size='small'
        data={rows}
        columns={[
          {
            colKey: 'day',
            title: t('日期'),
            width: 120,
            cell: ({ row }: { row: Day }) => fmtDateWeek(row.day)
          },
          {
            colKey: 'day_type',
            title: t('日子'),
            width: 150,
            cell: ({ row }: { row: Day }) =>
              [t(DAY_TYPE[row.day_type]), row.school_kind ? t(SCHOOL[row.school_kind]) : '', row.weather_kind ? t(WEATHER[row.weather_kind]) : '']
                .filter(Boolean)
                .join(' · ')
          },
          {
            colKey: 'visits',
            title: t('预测人次'),
            width: 200,
            cell: ({ row }: { row: Day }) =>
              !row.open ? (
                <Typography.Text theme='secondary'>{t('不营业')}</Typography.Text>
              ) : (
                <div>
                  {range(row.visits, data?.mae_visits, (n) => n.toFixed(1))}
                  <Bar value={row.visits} max={maxV} />
                </div>
              )
          },
          {
            colKey: 'revenue_fen',
            title: t('预测经营收入'),
            width: 240,
            cell: ({ row }: { row: Day }) =>
              row.open ? (
                <div>
                  {range(row.revenue_fen, data?.mae_revenue_fen, (n) => yuan(Math.round(n)))}
                  <Bar value={row.revenue_fen} max={maxR} />
                </div>
              ) : (
                '—'
              )
          },
          {
            colKey: 'basis',
            title: t('依据'),
            width: 170,
            cell: ({ row }: { row: Day }) => (row.basis ? `${t(BASIS[row.basis])}${row.samples ? ` · ${t('{{count}} 天', { count: row.samples })}` : ''}` : '—')
          },
          {
            colKey: 'weather_factor_visits',
            title: t('天气修正（人次 / 收入）'),
            width: 170,
            cell: ({ row }: { row: Day }) =>
              row.weather_factor_visits == null && row.weather_factor_revenue == null
                ? '—'
                : `${factor(row.weather_factor_visits)} / ${factor(row.weather_factor_revenue)}`
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        {t('仅供参考：按同类型日子（工作日 / 周末 / 节假日、星期几、是否校历假期）的历史平均预测，录了天气的天再按同天气的历史比值修正；括号里是“± 回测平均误差”的范围。不营业的天不预测。规则见 docs/data/forecast.md。')}
      </Typography.Text>
      <Params />
    </Space>
  )
}
