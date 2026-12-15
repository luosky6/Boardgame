import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Checkbox, Dialog, Input, InputNumber, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { useWrite } from '../common'
import { N_, useT } from '../../i18n'

type VoucherType = Schemas['VoucherTypeOut']
interface Form {
  id?: string
  version?: number
  platform: string
  name: string
  kind: 'FIXED_AMOUNT' | 'HOURS'
  face: string
  hours: number
  settle: string
  active: boolean
}

export const PLATFORM: Record<string, string> = { MEITUAN: N_('美团'), DOUYIN: N_('抖音'), DIANPING: N_('大众点评') }
const KIND: Record<string, string> = { FIXED_AMOUNT: N_('抵扣金额'), HOURS: N_('抵扣时长') }

/** 团购券类型（TXN-06）：门店在第三方平台卖的券。核销后按面值或时长抵扣，结算价用于对账。 */
export function Vouchers() {
  const { t } = useT()
  const { data = [] } = useQuery({
    queryKey: ['voucher-types'],
    queryFn: () => unwrap(api.GET('/api/v1/txn/admin/voucher-types'))
  })
  const [form, setForm] = useState<Form>()
  const save = useWrite(
    async ({ id, version, face, hours, settle, ...rest }: Form) => {
      const settle_price_fen = yuanToFen(settle)
      if (settle_price_fen === null) throw new Error(t('结算价格式不对'))
      const face_fen = rest.kind === 'FIXED_AMOUNT' ? yuanToFen(face) : null
      if (rest.kind === 'FIXED_AMOUNT' && !face_fen) throw new Error(t('面值格式不对'))
      const body = { ...rest, settle_price_fen, face_fen, hours: rest.kind === 'HOURS' ? hours : null }
      return id
        ? unwrap(api.PUT('/api/v1/txn/admin/voucher-types/{type_id}', { params: { path: { type_id: id } }, body: { ...body, version: version as number } }))
        : unwrap(api.POST('/api/v1/txn/admin/voucher-types', { body }))
    },
    [['voucher-types']]
  )
  const edit = (v?: VoucherType) =>
    setForm(
      v
        ? {
            ...v,
            kind: v.kind as Form['kind'],
            face: v.face_fen ? fenToYuan(v.face_fen) : '',
            hours: v.hours ?? 1,
            settle: fenToYuan(v.settle_price_fen)
          }
        : { platform: 'MEITUAN', name: '', kind: 'FIXED_AMOUNT', face: '', hours: 2, settle: '', active: true }
    )

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Button variant='outline' onClick={() => edit()}>
        {t('新建券类型')}
      </Button>
      <Table
        rowKey='id'
        size='small'
        data={data}
        columns={[
          { colKey: 'platform', title: t('平台'), width: 100, cell: ({ row }) => (PLATFORM[row.platform] ? t(PLATFORM[row.platform]) : row.platform) },
          { colKey: 'name', title: t('名称') },
          {
            colKey: 'kind',
            title: t('抵扣'),
            width: 140,
            cell: ({ row }) => (row.kind === 'HOURS' ? t('{{n}} 小时时长费', { n: row.hours }) : yuan(row.face_fen))
          },
          { colKey: 'settle_price_fen', title: t('结算价'), width: 100, cell: ({ row }) => yuan(row.settle_price_fen) },
          { colKey: 'active', title: t('状态'), width: 110, cell: ({ row }) => (row.active ? <Tag theme='success'>{t('在用')}</Tag> : <Tag>{t('停用')}</Tag>) },
          {
            colKey: 'op',
            title: '',
            width: 80,
            cell: ({ row }) => (
              <Button variant='text' onClick={() => edit(row)}>
                {t('编辑')}
              </Button>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        {t('结算价是平台实际打给门店的钱，对账时用；抵扣时长的券按所选玩家的时长费折算，最多抵到该玩家的时长费。')}
      </Typography.Text>
      <Dialog
        visible={!!form}
        header={form?.id ? t('编辑券类型') : t('新建券类型')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
        onClose={() => setForm(undefined)}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Space>
              <Select
                style={{ width: 140 }}
                value={form.platform}
                onChange={(v) => setForm({ ...form, platform: v as string })}
                options={Object.entries(PLATFORM).map(([value, label]) => ({ value, label: t(label) }))}
              />
              <Input placeholder={t('名称')} maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            </Space>
            <Space align='center'>
              <Select
                style={{ width: 140 }}
                value={form.kind}
                onChange={(v) => setForm({ ...form, kind: v as Form['kind'] })}
                options={Object.entries(KIND).map(([value, label]) => ({ value, label: t(label) }))}
              />
              {form.kind === 'FIXED_AMOUNT' ? (
                <Input style={{ width: 140 }} suffix={t('元')} placeholder={t('面值')} value={form.face} onChange={(v) => setForm({ ...form, face: String(v) })} />
              ) : (
                <InputNumber min={1} max={24} suffix={t('小时')} value={form.hours} onChange={(v) => setForm({ ...form, hours: Number(v) || 1 })} />
              )}
            </Space>
            <Input style={{ width: 200 }} suffix={t('元')} placeholder={t('结算价')} value={form.settle} onChange={(v) => setForm({ ...form, settle: String(v) })} />
            <Checkbox checked={form.active} onChange={(v) => setForm({ ...form, active: v })}>
              {t('在用（停用后收银时不再显示）')}
            </Checkbox>
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
