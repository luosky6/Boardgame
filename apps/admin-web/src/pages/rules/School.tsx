import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, DatePicker, Dialog, Input, Popconfirm, Select, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { SCHOOL } from '../analytics/External'
import { useWrite } from '../common'
import { useT } from '../../i18n'

type Kind = Schemas['SchoolPeriodIn']['kind']

interface Form {
  id?: string
  version?: number
  name: string
  kind: Kind
  start_day: string
  end_day: string
}

/** 校历（DAT-09，S13d spec §3.2）：上课、考试周、假期时段；只用于外部因素报表，不影响计价。 */
export function SchoolRules() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['dat-school'], queryFn: () => unwrap(api.GET('/api/v1/dat/school-periods')) })
  const [form, setForm] = useState<Form>()
  const save = useWrite(
    (f: Form) => {
      const body = { name: f.name, kind: f.kind, start_day: f.start_day, end_day: f.end_day }
      return f.id
        ? unwrap(api.PUT('/api/v1/dat/school-periods/{period_id}', { params: { path: { period_id: f.id } }, body: { ...body, version: f.version! } }))
        : unwrap(api.POST('/api/v1/dat/school-periods', { body }))
    },
    [['dat-school'], ['dat-external']]
  )
  const remove = useWrite((id: string) => unwrap(api.DELETE('/api/v1/dat/school-periods/{period_id}', { params: { path: { period_id: id } } })), [['dat-school'], ['dat-external']], t('已删除'))

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <Button onClick={() => setForm({ name: '', kind: 'TERM', start_day: '', end_day: '' })}>{t('新建时段')}</Button>
        <Typography.Text theme='secondary'>{t('同类型的时段不能重叠；考试周可以落在上课时段里；假期不能和上课、考试周重叠。没有时段的日子在报表里算"未录入"。')}</Typography.Text>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={data ?? []}
        empty={t('还没有校历')}
        columns={[
          { colKey: 'name', title: t('名称'), width: 200 },
          { colKey: 'kind', title: t('类型'), width: 100, cell: ({ row }) => t(SCHOOL[row.kind]) },
          { colKey: 'period', title: t('时间（含首尾）'), cell: ({ row }) => `${row.start_day} ~ ${row.end_day}` },
          {
            colKey: 'op',
            title: t('操作'),
            width: 140,
            cell: ({ row }) => (
              <Space size={4}>
                <Button variant='text' theme='primary' onClick={() => setForm({ ...row })}>
                  {t('编辑')}
                </Button>
                <Popconfirm content={t('删除这个时段？')} onConfirm={() => remove.mutate(row.id)}>
                  <Button variant='text' theme='danger'>
                    {t('删除')}
                  </Button>
                </Popconfirm>
              </Space>
            )
          }
        ]}
      />
      <Dialog
        visible={!!form}
        header={form?.id ? t('编辑时段') : t('新建时段')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input placeholder={t('名称，例如 2026 秋季学期（最多 32 字）')} maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            <Select value={form.kind} options={Object.entries(SCHOOL).map(([value, label]) => ({ value, label: t(label) }))} onChange={(v) => setForm({ ...form, kind: v as Kind })} />
            <Space align='center'>
              <span>{t('开始')}</span>
              <DatePicker value={form.start_day} onChange={(v) => setForm({ ...form, start_day: String(v) })} />
              <span>{t('结束')}</span>
              <DatePicker value={form.end_day} onChange={(v) => setForm({ ...form, end_day: String(v) })} />
            </Space>
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
