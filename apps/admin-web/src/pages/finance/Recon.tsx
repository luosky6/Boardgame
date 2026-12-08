import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, DatePicker, Dialog, Drawer, Input, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { parseReconCsv, TEMPLATES, type ReconRow } from '../../csv'
import { yuan, yuanToFen } from '../../money'
import { useSession } from '../../session'
import { fmtTime, useWrite } from '../common'
import { PLATFORM } from '../rules/Vouchers'
import { OrderDrawer } from './OrderDrawer'
import { Detail, DetailHead, Empty, Pill, Section } from '../../components/Detail'

type Channel = Schemas['ReconIn']['channel']
const CHANNELS: Record<Channel, string> = { WECHAT: '微信支付', VOUCHER: '团购券', CASH: '现金', OTHER_OFFLINE: '店内收款码' }
const BATCH_STATUS: Record<string, [string, 'success' | 'warning' | 'default']> = {
  BALANCED: ['已平', 'success'],
  HAS_DIFF: ['有差异', 'warning'],
  RESOLVED: ['已处理', 'default']
}
const RESULT: Record<string, string> = {
  MATCHED: '一致',
  AMOUNT_MISMATCH: '金额不一致',
  ONLY_EXTERNAL: '只在对方',
  ONLY_INTERNAL: '只在系统'
}
const KIND: Record<string, string> = { PAY: '支付', REFUND: '退款', VOUCHER: '券', TOTAL: '合计' }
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
        <DatePicker value={day} onChange={(v) => setDay(String(v ?? ''))} placeholder='营业日' clearable />
        <Button variant='outline' loading={isFetching} onClick={() => refetch()}>
          刷新
        </Button>
        {can('txn.reconcile') && (
          <Button theme='primary' onClick={() => setCreating(true)}>
            新建对账
          </Button>
        )}
        <Typography.Text theme='secondary'>同一渠道同一营业日可以多次对账，以最新一次为准。</Typography.Text>
      </Space>
      <Table
        rowKey='id'
        data={data}
        onRowClick={({ row }) => setOpen(row.id)}
        columns={[
          { colKey: 'business_day', title: '营业日', width: 120 },
          {
            colKey: 'channel',
            title: '渠道',
            width: 160,
            cell: ({ row }) => `${CHANNELS[row.channel as Channel] ?? row.channel}${row.platform ? ` · ${PLATFORM[row.platform] ?? row.platform}` : ''}`
          },
          { colKey: 'internal_fen', title: '系统', width: 110, cell: ({ row }) => yuan(row.internal_fen) },
          { colKey: 'external_fen', title: '对方 / 清点', width: 110, cell: ({ row }) => yuan(row.external_fen) },
          { colKey: 'matched_count', title: '一致', width: 70 },
          { colKey: 'diff_count', title: '差异', width: 70 },
          {
            colKey: 'status',
            title: '状态',
            width: 90,
            cell: ({ row }) => {
              const [label, theme] = BATCH_STATUS[row.status] ?? [row.status, 'default']
              return <Tag theme={theme}>{label}</Tag>
            }
          },
          { colKey: 'created_at', title: '对账时间', cell: ({ row }) => fmtTime(row.created_at) }
        ]}
      />
      {creating && <CreateDialog onClose={() => setCreating(false)} onCreated={(id) => setOpen(id)} />}
      <BatchDrawer batchId={open} onClose={() => setOpen(undefined)} />
    </Space>
  )
}

function CreateDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (id: string) => void }) {
  const [channel, setChannel] = useState<Channel>('CASH')
  const [platform, setPlatform] = useState('MEITUAN')
  const [day, setDay] = useState('')
  const [counted, setCounted] = useState('')
  const [rows, setRows] = useState<ReconRow[]>()
  const [fileNote, setFileNote] = useState('')
  const save = useWrite(
    async () => {
      if (!day) throw new Error('请选择营业日')
      const body: Schemas['ReconIn'] = { channel, business_day: day, rows: [] }
      if (importing(channel)) {
        if (!rows) throw new Error('请先选择账单文件')
        body.rows = rows
        if (channel === 'VOUCHER') body.platform = platform
      } else {
        const fen = yuanToFen(counted)
        if (fen === null) throw new Error('清点金额格式不对')
        body.counted_fen = fen
      }
      return unwrap(api.POST('/api/v1/txn/reconciliations', { body }))
    },
    [['reconciliations']],
    '对账完成'
  )
  const onFile = async (file?: File) => {
    setRows(undefined)
    if (!file || (channel !== 'WECHAT' && channel !== 'VOUCHER')) return
    const out = parseReconCsv(await file.text(), channel)
    if ('error' in out) setFileNote(`不能导入：${out.error}`)
    else {
      setRows(out.rows)
      setFileNote(`已读取 ${out.rows.length} 行`)
    }
  }
  return (
    <Dialog
      visible
      header='新建对账'
      confirmBtn={{ content: '开始对账', loading: save.isPending }}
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
            options={Object.entries(CHANNELS).map(([value, label]) => ({ value, label }))}
          />
          {channel === 'VOUCHER' && (
            <Select
              style={{ width: 140 }}
              value={platform}
              onChange={(v) => setPlatform(v as string)}
              options={Object.entries(PLATFORM).map(([value, label]) => ({ value, label }))}
            />
          )}
          <DatePicker value={day} onChange={(v) => setDay(String(v ?? ''))} placeholder='营业日' />
        </Space>
        {importing(channel) ? (
          <>
            <input type='file' accept='.csv,text/csv' onChange={(e) => onFile(e.target.files?.[0])} />
            <Space>
              <Typography.Text theme={rows ? 'success' : 'secondary'}>{fileNote || '选择对方账单（CSV）'}</Typography.Text>
              <Button
                variant='text'
                onClick={() =>
                  channel === 'WECHAT' || channel === 'VOUCHER'
                    ? download(`对账模板-${CHANNELS[channel]}.csv`, TEMPLATES[channel])
                    : undefined
                }
              >
                下载模板
              </Button>
            </Space>
          </>
        ) : (
          <Input suffix='元' placeholder='清点金额' value={counted} onChange={(v) => setCounted(String(v))} />
        )}
        <Typography.Text theme='secondary'>
          {importing(channel)
            ? '支付按确认时间、退款按完成时间、团购券按核销时间归入营业日；团购券比对结算价。'
            : '系统金额 = 当日确认的收款 − 当日完成的退款。'}
        </Typography.Text>
      </Space>
    </Dialog>
  )
}

function BatchDrawer({ batchId, onClose }: { batchId?: string; onClose: () => void }) {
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
    '已处理'
  )
  const diffs = data?.items.filter((x) => x.result !== 'MATCHED') ?? []
  const matched = data?.items.filter((x) => x.result === 'MATCHED') ?? []
  const columns = [
    { colKey: 'kind', title: '类型', width: 70, cell: ({ row }: { row: Schemas['ReconItemOut'] }) => KIND[row.kind] ?? row.kind },
    {
      colKey: 'result',
      title: '结果',
      width: 110,
      cell: ({ row }: { row: Schemas['ReconItemOut'] }) => <Pill tone={row.result === 'MATCHED' ? 'green' : 'orange'}>{RESULT[row.result] ?? row.result}</Pill>
    },
    {
      colKey: 'order_code',
      title: '订单',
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
    { colKey: 'external_ref', title: '对方单号', cell: ({ row }: { row: Schemas['ReconItemOut'] }) => row.external_ref ?? '' },
    { colKey: 'internal_fen', title: '系统', width: 90, cell: ({ row }: { row: Schemas['ReconItemOut'] }) => yuan(row.internal_fen) },
    { colKey: 'external_fen', title: '对方', width: 90, cell: ({ row }: { row: Schemas['ReconItemOut'] }) => yuan(row.external_fen) }
  ]
  return (
    <Drawer className='detail-drawer' visible={!!batchId} size='800px' header='对账详情' footer={false} onClose={onClose}>
      {data && (
        <Detail>
          <DetailHead
            code={`营业日 ${data.business_day}`}
            title={`${CHANNELS[data.channel as Channel] ?? data.channel}对账`}
            status={
              BATCH_STATUS[data.status] && (
                <Pill tone={data.status === 'BALANCED' ? 'green' : data.status === 'HAS_DIFF' ? 'orange' : 'gray'}>{BATCH_STATUS[data.status][0]}</Pill>
              )
            }
            stats={[
              { label: '系统金额', value: yuan(data.internal_fen) },
              { label: '对方金额', value: yuan(data.external_fen) },
              { label: '一致', value: `${data.matched_count} 条` },
              { label: '差异', value: `${data.diff_count} 条` }
            ]}
          />
          <Section title={`差异 · ${diffs.length}`} flush={diffs.length > 0}>
            {diffs.length === 0 ? (
              <Empty>没有差异，两边金额一致</Empty>
            ) : (
              <Table
                rowKey='id'
                size='small'
                data={diffs}
                columns={[
                  ...columns,
                  {
                    colKey: 'op',
                    title: '处理',
                    width: 160,
                    cell: ({ row }: { row: Schemas['ReconItemOut'] }) =>
                      row.resolved_at ? (
                        <Typography.Text theme='secondary'>{row.resolution_note}</Typography.Text>
                      ) : can('txn.reconcile') ? (
                        <Button variant='outline' onClick={() => (setResolving(row.id), setNote(''))}>
                          处理
                        </Button>
                      ) : (
                        <Pill tone='orange'>未处理</Pill>
                      )
                  }
                ]}
              />
            )}
          </Section>
          {matched.length > 0 && (
            <Section title={`一致 · ${matched.length}`} flush>
              <Table rowKey='id' size='small' data={matched} columns={columns} />
            </Section>
          )}
        </Detail>
      )}
      <Dialog
        visible={!!resolving}
        header='处理差异'
        confirmBtn={{ content: '确定', loading: resolve.isPending }}
        onConfirm={() => {
          if (!note.trim()) return
          resolve.mutate(undefined, { onSuccess: () => setResolving(undefined) })
        }}
        onClose={() => setResolving(undefined)}
      >
        <Input placeholder='说明（必填），例如：平台次日到账' maxlength={64} value={note} onChange={(v) => setNote(String(v))} />
        <Typography.Text theme='secondary'>处理只记录说明，不会改动订单、支付或资金。</Typography.Text>
      </Dialog>
      <OrderDrawer orderId={order} onClose={() => setOrder(undefined)} />
    </Drawer>
  )
}
