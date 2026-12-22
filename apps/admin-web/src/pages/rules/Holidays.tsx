import { dictLabel } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, DatePicker, Input, Select, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'
import { useT } from '../../i18n'

type Item = Schemas['HolidayItem']

/** 节假日日历：覆盖"周六日为周末节假日"的默认规则（法定节假日设为周末节假日，调休上班日设为工作日）。整年替换。 */
export function Holidays() {
  const { t } = useT()
  const [year, setYear] = useState(new Date().getFullYear())
  const { data } = useQuery({
    queryKey: ['holidays', year],
    queryFn: () => unwrap(api.GET('/api/v1/txn/holidays', { params: { query: { year } } }))
  })
  const [items, setItems] = useState<Item[]>([])
  const [day, setDay] = useState('')
  useEffect(() => setItems(data ?? []), [data])
  const save = useWrite(
    (list: Item[]) => unwrap(api.PUT('/api/v1/txn/holidays', { body: { year, items: list } })),
    [['holidays', String(year)]]
  )
  const update = (i: number, patch: Partial<Item>) => setItems(items.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  const add = () => {
    if (!day || !day.startsWith(String(year)) || items.some((x) => x.day === day)) return
    setItems([...items, { day, day_type: 'HOLIDAY' as const, note: null }].sort((a, b) => a.day.localeCompare(b.day)))
    setDay('')
  }

  return (
    <Space direction='vertical' style={{ width: 720, paddingTop: 16 }}>
      <Space align='center'>
        <Select
          style={{ width: 120 }}
          value={year}
          onChange={(v) => setYear(Number(v))}
          options={[-1, 0, 1].map((d) => ({ value: new Date().getFullYear() + d, label: t('{{year}} 年', { year: new Date().getFullYear() + d }) }))}
        />
        <DatePicker value={day} onChange={(v) => setDay(String(v ?? ''))} placeholder={t('选择 {{year}} 年的日期', { year })} />
        <Button variant='outline' onClick={add}>
          {t('添加')}
        </Button>
        <Button loading={save.isPending} onClick={() => save.mutate(items)}>
          {t('保存 {{year}} 年', { year })}
        </Button>
      </Space>
      <Typography.Text theme='secondary'>{t('没有列出的日期：周六、周日按周末节假日，其余按工作日。')}</Typography.Text>
      <Table
        rowKey='day'
        data={items}
        columns={[
          { colKey: 'day', title: t('日期'), width: 140 },
          {
            colKey: 'day_type',
            title: t('按'),
            width: 180,
            cell: ({ rowIndex, row }) => (
              <Select
                value={row.day_type}
                onChange={(v) => update(rowIndex, { day_type: v as Item['day_type'] })}
                options={[
                  { value: 'HOLIDAY', label: dictLabel('txn.day_type', 'HOLIDAY') },
                  { value: 'WORKDAY', label: t('工作日（调休上班）') }
                ]}
              />
            )
          },
          {
            colKey: 'note',
            title: t('说明'),
            cell: ({ rowIndex, row }) => (
              <Input maxlength={32} value={row.note ?? ''} onChange={(v) => update(rowIndex, { note: String(v) || null })} />
            )
          },
          {
            colKey: 'op',
            title: '',
            width: 80,
            cell: ({ rowIndex }) => (
              <Button variant='text' theme='danger' onClick={() => setItems(items.filter((_, j) => j !== rowIndex))}>
                {t('删除')}
              </Button>
            )
          }
        ]}
      />
    </Space>
  )
}
