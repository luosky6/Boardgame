import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, DatePicker, Dialog, Drawer, Input, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { parseReconCsv, TEMPLATES, type ReconRow } from '../../csv'
import { useT } from '../../i18n'
import { yuan, yuanToFen } from '../../money'
import { useSession } from '../../session'
import { fmtTime, useWrite } from '../common'
import { PLATFORM } from '../rules/Vouchers'
import { OrderDrawer } from './OrderDrawer'
import { Detail, DetailHead, Empty, Pill, Section } from '../../components/Detail'
import { PAY_CHANNEL } from '@boardgame/labels'
import { N_ } from '@boardgame/i18n'

type Channel = Schemas['ReconIn']['channel']
// 可对账的渠道（顺序即下拉顺序）；中文名取 @boardgame/labels
const CHANNELS = Object.fromEntries(
  (['WECHAT', 'VOUCHER', 'CASH', 'OTHER_OFFLINE'] as const).map((c) => [c, PAY_CHANNEL[c]])
) as Record<Channel, string>
const BATCH_STATUS: Record<string, [string, 'success' | 'warning' | 'default']> = {
  BALANCED: [N_('已平'), 'success'],
  HAS_DIFF: [N_('有差异'), 'warning'],
  RESOLVED: [N_('已处理'), 'default']
}
const RESULT: Record<string, string> = {
  MATCHED: N_('一致'),
  AMOUNT_MISMATCH: N_('金额不一致'),
  ONLY_EXTERNAL: N_('只在对方'),
  ONLY_INTERNAL: N_('只在系统')
}
const KIND: Record<string, string> = { PAY: N_('支付'), REFUND: N_('退款'), VOUCHER: N_('券'), TOTAL: N_('合计') }
const importing = (c: Channel) => c === 'WECHAT' || c === 'VOUCHER'

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob(['﻿' + text], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

/** M-08 · 对账（TXN-09，S5d spec §4.1）：按渠道、营业日；导入对方账单或录入清点金额。 */
export function Reconciliations() {
  const { t } = useT()
  const { can } = useSession()
  const [day, setDay] = useState('')
  const [creating, setCreating] = useState(false)
  const [open, setOpen] = useState<string>()
  const { data = [], isFetching, refetch } = useQuery({
    queryKey: ['reconciliations', day],
    queryFn: () => unwrap(api.GET('/api/v1/txn/reconciliations', { params: { query: { business_day: day || undefined } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <DatePicker value={day} onChange={(v) => setDay(String(v ?? ''))} placeholder={t('营业日')} clearable />
        <Button variant='outline' loading={isFetching} onClick={() => refetch()}>
          {t('刷新')}
        </Button>
        {can('txn.reconcile') && (
          <Button theme='primary' onClick={() => setCreating(true)}>
            {t('新建对账')}
          </Button>
        )}
        <Typography.Text theme='secondary'>{t('同一渠道同一营业日可以多次对账，以最新一次为准。')}</Typography.Text>
      </Space>
      <Table
        rowKey='id'
        data={data}
        onRowClick={({ row }) => setOpen(row.id)}
        columns={[
          { colKey: 'business_day', title: t('营业日'), width: 120 },
          {
            colKey: 'channel',
            title: t('渠道'),
            width: 160,
            cell: ({ row }) => `${t(CHANNELS[row.channel as Channel] ?? row.channel)}${row.platform ? ` · ${t(PLATFORM[row.platform] ?? row.platform)}` : ''}`
          },
          { colKey: 'internal_fen', title: t('系统'), width: 110, cell: ({ row }) => yuan(row.internal_fen) },
          { colKey: 'external_fen', title: t('对方 / 清点'), width: 110, cell: ({ row }) => yuan(row.external_fen) },
          { colKey: 'matched_count', title: t('一致'), width: 70 },
          { colKey: 'diff_count', title: t('差异'), width: 70 },
          {
            colKey: 'status',
            title: t('状态'),
            width: 110,
            cell: ({ row }) => {
              const [label, theme] = BATCH_STATUS[row.status] ?? [row.status, 'default']
              return <Tag theme={theme}>{t(label)}</Tag>
            }
          },
          { colKey: 'created_at', title: t('对账时间'), cell: ({ row }) => fmtTime(row.created_at) }
        ]}
      />
      {creating && <CreateDialog onClose={() => setCreating(false)} onCreated={(id) => setOpen(id)} />}
      <BatchDrawer batchId={open} onClose={() => setOpen(undefined)} />
    </Space>
  )
}

function CreateDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (id: string) => void }) {
  const { t } = useT()
  const [channel, setChannel] = useState<Channel>('CASH')
  const [platform, setPlatform] = useState('MEITUAN')
  const [day, setDay] = useState('')
  const [counted, setCounted] = useState('')
  const [rows, setRows] = useState<ReconRow[]>()
  const [fileNote, setFileNote] = useState('')
  const save = useWrite(
    async () => {
      if (!day) throw new Error(t('请选择营业日'))
      const body: Schemas['ReconIn'] = { channel, business_day: day, rows: [] }
      if (importing(channel)) {
        if (!rows) throw new Error(t('请先选择账单文件'))
        body.rows = rows
        if (channel === 'VOUCHER') body.platform = platform
      } else {
        const fen = yuanToFen(counted)
        if (fen === null) throw new Error(t('清点金额格式不对'))
        body.counted_fen = fen
      }
      return unwrap(api.POST('/api/v1/txn/reconciliations', { body }))
    },
    [['reconciliations']],
    t('对账完成')
  )
  const onFile = async (file?: File) => {
    setRows(undefined)
    if (!file || (channel !== 'WECHAT' && channel !== 'VOUCHER')) return
    const out = parseReconCsv(await file.text(), channel)
    if ('error' in out) setFileNote(t('不能导入：{{error}}', { error: out.error }))
    else {
      setRows(out.rows)
      setFileNote(t('已读取 {{n}} 行', { n: out.rows.length }))
    }
  }
  return (
    <Dialog
      visible
      header={t('新建对账')}
      confirmBtn={{ content: t('开始对账'), loading: save.isPending }}
      onConfirm={() => save.mutate(undefined, { onSuccess: (b) => (onClose(), onCreated(b.id)) })}
      onClose={onClose}
    >
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space align='center'>
          <Select
            style={{ width: 160 }}
            value={channel}
            onChange={(v) => {
              setChannel(v as Channel)
              setRows(undefined)
              setFileNote('')
            }}
            options={Object.entries(CHANNELS).map(([value, label]) => ({ value, label: t(label) }))}
          />
          {channel === 'VOUCHER' && (
            <Select
              style={{ width: 140 }}
              value={platform}
              onChange={(v) => setPlatform(v as string)}
              options={Object.entries(PLATFORM).map(([value, label]) => ({ value, label: t(label) }))}
            />
          )}
          <DatePicker value={day} onChange={(v) => setDay(String(v ?? ''))} placeholder={t('营业日')} />
        </Space>
        {importing(channel) ? (
          <>
            <input type='file' accept='.csv,text/csv' onChange={(e) => onFile(e.target.files?.[0])} />
            <Space>
              <Typography.Text theme={rows ? 'success' : 'secondary'}>{fileNote || t('选择对方账单（CSV）')}</Typography.Text>
              <Button
                variant='text'
                onClick={() =>
                  channel === 'WECHAT' || channel === 'VOUCHER'
                    ? download(`${t('对账模板')}-${t(CHANNELS[channel])}.csv`, TEMPLATES[channel])
                    : undefined
                }
              >
                {t('下载模板')}
              </Button>
            </Space>
          </>
        ) : (
          <Input suffix={t('元')} placeholder={t('清点金额')} value={counted} onChange={(v) => setCounted(String(v))} />
        )}
        <Typography.Text theme='secondary'>
          {importing(channel)
            ? t('支付按确认时间、退款按完成时间、团购券按核销时间归入营业日；团购券比对结算价。')
            : t('系统金额 = 当日确认的收款 − 当日完成的退款。')}
        </Typography.Text>
      </Space>
    </Dialog>
  )
}

function BatchDrawer({ batchId, onClose }: { batchId?: string; onClose: () => void }) {
  const { t } = useT()
  const { can } = useSession()
  const [resolving, setResolving] = useState<string>()
  const [note, setNote] = useState('')
  const [order, setOrder] = useState<string>()
  const { data } = useQuery({
    queryKey: ['reconciliation', batchId],
    enabled: !!batchId,
    queryFn: () => unwrap(api.GET('/api/v1/txn/reconciliations/{batch_id}', { params: { path: { batch_id: batchId as string } } }))
  })
  const resolve = useWrite(
    () =>
      unwrap(
        api.POST('/api/v1/txn/reconciliation-items/{item_id}/resolve', {
          params: { path: { item_id: resolving as string } },
          body: { note: note.trim() }
        })
      ),
    [['reconciliation', batchId ?? ''], ['reconciliations']],
    t('已处理')
  )
  const diffs = data?.items.filter((x) => x.result !== 'MATCHED') ?? []
  const matched = data?.items.filter((x) => x.result === 'MATCHED') ?? []
  const columns = [
    { colKey: 'kind', title: t('类型'), width: 70, cell: ({ row }: { row: Schemas['ReconItemOut'] }) => t(KIND[row.kind] ?? row.kind) },
    {
      colKey: 'result',
      title: t('结果'),
      width: 110,
      cell: ({ row }: { row: Schemas['ReconItemOut'] }) => <Pill tone={row.result === 'MATCHED' ? 'green' : 'orange'}>{t(RESULT[row.result] ?? row.result)}</Pill>
    },
    {
      colKey: 'order_code',
      title: t('订单'),
      width: 150,
      cell: ({ row }: { row: Schemas['ReconItemOut'] }) =>
        row.order_id ? (
          <Button variant='text' size='small' onClick={() => setOrder(row.order_id as string)}>
            {row.order_code}
          </Button>
        ) : (
          ''
        )
    },
    { colKey: 'external_ref', title: t('对方单号'), cell: ({ row }: { row: Schemas['ReconItemOut'] }) => row.external_ref ?? '' },
    { colKey: 'internal_fen', title: t('系统'), width: 90, cell: ({ row }: { row: Schemas['ReconItemOut'] }) => yuan(row.internal_fen) },
    { colKey: 'external_fen', title: t('对方'), width: 90, cell: ({ row }: { row: Schemas['ReconItemOut'] }) => yuan(row.external_fen) }
  ]
  return (
    <Drawer className='detail-drawer' visible={!!batchId} size='800px' header={t('对账详情')} footer={false} onClose={onClose}>
      {data && (
        <Detail>
          <DetailHead
            code={t('营业日 {{day}}', { day: data.business_day })}
            title={t('{{channel}}对账', { channel: t(CHANNELS[data.channel as Channel] ?? data.channel) })}
            status={
              BATCH_STATUS[data.status] && (
                <Pill tone={data.status === 'BALANCED' ? 'green' : data.status === 'HAS_DIFF' ? 'orange' : 'gray'}>{t(BATCH_STATUS[data.status][0])}</Pill>
              )
            }
            stats={[
              { label: t('系统金额'), value: yuan(data.internal_fen) },
              { label: t('对方金额'), value: yuan(data.external_fen) },
              { label: t('一致'), value: t('{{n}} 条', { n: data.matched_count }) },
              { label: t('差异'), value: t('{{n}} 条', { n: data.diff_count }) }
            ]}
          />
          <Section title={t('差异 · {{n}}', { n: diffs.length })} flush={diffs.length > 0}>
            {diffs.length === 0 ? (
              <Empty>{t('没有差异，两边金额一致')}</Empty>
            ) : (
              <Table
                rowKey='id'
                size='small'
                data={diffs}
                columns={[
                  ...columns,
                  {
                    colKey: 'op',
                    title: t('处理'),
                    width: 160,
                    cell: ({ row }: { row: Schemas['ReconItemOut'] }) =>
                      row.resolved_at ? (
                        <Typography.Text theme='secondary'>{row.resolution_note}</Typography.Text>
                      ) : can('txn.reconcile') ? (
                        <Button variant='outline' onClick={() => (setResolving(row.id), setNote(''))}>
                          {t('处理')}
                        </Button>
                      ) : (
                        <Pill tone='orange'>{t('未处理')}</Pill>
                      )
                  }
                ]}
              />
            )}
          </Section>
          {matched.length > 0 && (
            <Section title={t('一致 · {{n}}', { n: matched.length })} flush>
              <Table rowKey='id' size='small' data={matched} columns={columns} />
            </Section>
          )}
        </Detail>
      )}
      <Dialog
        visible={!!resolving}
        header={t('处理差异')}
        confirmBtn={{ content: t('确定'), loading: resolve.isPending }}
        onConfirm={() => {
          if (!note.trim()) return
          resolve.mutate(undefined, { onSuccess: () => setResolving(undefined) })
        }}
        onClose={() => setResolving(undefined)}
      >
        <Input placeholder={t('说明（必填），例如：平台次日到账')} maxlength={64} value={note} onChange={(v) => setNote(String(v))} />
        <Typography.Text theme='secondary'>{t('处理只记录说明，不会改动订单、支付或资金。')}</Typography.Text>
      </Dialog>
      <OrderDrawer orderId={order} onClose={() => setOrder(undefined)} />
    </Drawer>
  )
}
