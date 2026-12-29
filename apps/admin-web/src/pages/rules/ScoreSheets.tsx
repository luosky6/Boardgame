/** M-06 规则库 · 计分表（S35，GAM-18）：核对计分项和试算题，发布后"结算分数"才会出现 */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Alert, Button, Drawer, Popconfirm, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { Detail, DetailHead, Section } from '../../components/Detail'
import { DictPill, DictTag } from '../../dicts'
import { useT } from '../../i18n'
import { fmtTime, useWrite } from '../common'

type Sheet = Schemas['SheetRow']
type Item = Sheet['items'][number]
const LIST = ['rul-sheets']

export function ScoreSheets() {
  const { t } = useT()
  const [open, setOpen] = useState<string>()
  const { data = [], isPending } = useQuery({ queryKey: LIST, queryFn: () => unwrap(api.GET('/api/v1/rul/sheets')) })
  const cur = data.find((x) => x.id === open)
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Alert theme='info' message={t('发布后，顾客和店员的桌游助手里会出现"结算分数"。计分表引用的规则有改动时会自动停用，核对后重新发布。')} />
      <Table
        rowKey='id'
        loading={isPending}
        data={data}
        columns={[
          { colKey: 'name', title: t('桌游'), cell: ({ row }: { row: Sheet }) => <b>{row.name}</b> },
          { colKey: 'version_no', title: t('版次'), width: 80, cell: ({ row }: { row: Sheet }) => t('第 {{n}} 版', { n: row.version_no }) },
          { colKey: 'status', title: t('状态'), width: 130, cell: ({ row }: { row: Sheet }) => <DictTag type='rul.sheet_status' value={row.status} /> },
          { colKey: 'created_at', title: t('时间'), width: 170, cell: ({ row }: { row: Sheet }) => fmtTime(row.published_at ?? row.created_at) },
          {
            colKey: 'op',
            title: t('操作'),
            width: 90,
            cell: ({ row }: { row: Sheet }) => (
              <Button variant='text' theme='primary' onClick={() => setOpen(row.id)}>
                {row.status === 'DRAFT' || row.status === 'REVIEW' ? t('核对') : t('查看')}
              </Button>
            )
          }
        ]}
      />
      <Drawer className='detail-drawer' visible={!!cur} size='720px' header={t('计分表')} footer={false} destroyOnClose onClose={() => setOpen(undefined)}>
        {cur && <SheetPanel x={cur} />}
      </Drawer>
    </Space>
  )
}

function SheetPanel({ x }: { x: Sheet }) {
  const { t } = useT()
  const at = { params: { path: { sheet_id: x.id }, header: { 'Idempotency-Key': crypto.randomUUID() } } }
  const publish = useWrite(() => unwrap(api.POST('/api/v1/rul/sheets/{sheet_id}/publish', at)), [LIST], t('已发布'))
  const disable = useWrite(() => unwrap(api.POST('/api/v1/rul/sheets/{sheet_id}/disable', at)), [LIST], t('已停用'))
  const can = ['DRAFT', 'REVIEW', 'DISABLED'].includes(x.status)
  const points = (i: Item): string => {
    if (i.kind === 'POINTS') return t('填多少就是多少分')
    if (i.kind === 'COUNT') return t('每个 {{n}} 分', { n: i.per })
    if (i.kind === 'GROUP') return t('每 {{size}} 个 {{n}} 分，不足不计', { size: i.size, n: i.per })
    if (i.kind === 'CHECK') return t('达成得 {{n}} 分', { n: i.points })
    if (i.kind === 'CHOICE') return i.options.map((o) => t('{{name}} {{n}} 分', { name: o.label, n: o.points })).join(t('；'))
    if (i.kind === 'TABLE') return t('0 个起依次为 {{list}} 分', { list: i.scores.join('、') })
    return t('每种符号按数量的平方计分，每集齐一套另加 {{n}} 分', { n: i.per_set })
  }
  return (
    <Detail>
      <DetailHead
        title={x.name}
        status={<DictPill type='rul.sheet_status' value={x.status} />}
        sub={t('第 {{n}} 版', { n: x.version_no })}
        stats={[
          { label: t('计分项'), value: x.items.length },
          { label: t('试算题'), value: x.cases.length }
        ]}
        actions={
          <Space size={8}>
            {(x.status === 'PUBLISHED' || x.status === 'REVIEW') && (
              <Popconfirm content={t('停用后，"结算分数"不再显示，已经保存的对局不受影响。')} onConfirm={() => disable.mutate(undefined)}>
                <Button variant='outline' loading={disable.isPending}>
                  {t('停用')}
                </Button>
              </Popconfirm>
            )}
            {can && (
              <Popconfirm content={t('发布后立刻用来结算分数，原来的版本退役。')} onConfirm={() => publish.mutate(undefined)}>
                <Button theme='primary' disabled={x.problems.length > 0} loading={publish.isPending}>
                  {t('发布')}
                </Button>
              </Popconfirm>
            )}
          </Space>
        }
      />
      {can && x.problems.length > 0 && <Alert theme='warning' message={t('现在还不能发布：{{why}}', { why: x.problems.join(t('；')) })} />}
      {x.changed.length > 0 && <Alert theme='warning' message={t('这些规则条目改过了，请核对计分项：{{list}}', { list: x.changed.join('、') })} />}
      <Section title={t('计分项')}>
        <Table
          rowKey='key'
          size='small'
          data={x.items}
          columns={[
            {
              colKey: 'name',
              title: t('计分项'),
              cell: ({ row }: { row: Item }) => (
                <Space direction='vertical' size={2}>
                  <b>{row.name}</b>
                  <Typography.Text theme='secondary'>{row.how}</Typography.Text>
                </Space>
              )
            },
            { colKey: 'points', title: t('怎么计分'), cell: ({ row }: { row: Item }) => points(row) },
            { colKey: 'refs', title: t('依据'), width: 120, cell: ({ row }: { row: Item }) => row.refs.join('、') }
          ]}
        />
      </Section>
      <Section title={t('平局和范围')}>
        <Typography.Paragraph>{x.tie_note}</Typography.Paragraph>
        <Typography.Paragraph>{x.scope}</Typography.Paragraph>
      </Section>
      <Section title={t('试算题')}>
        <Typography.Text theme='secondary'>{t('发布前会用这些题自动验算，有一题对不上就不能发布。')}</Typography.Text>
        <Table
          rowKey='name'
          size='small'
          data={x.cases}
          columns={[
            { colKey: 'name', title: t('情况') },
            { colKey: 'totals', title: t('各玩家总分'), cell: ({ row }: { row: Sheet['cases'][number] }) => row.totals.join(' / ') },
            {
              colKey: 'winners',
              title: t('获胜'),
              cell: ({ row }: { row: Sheet['cases'][number] }) => (row.winners.length ? row.winners.map((i) => t('玩家 {{n}}', { n: i + 1 })).join('、') : t('还没分出胜负'))
            }
          ]}
        />
      </Section>
    </Detail>
  )
}
