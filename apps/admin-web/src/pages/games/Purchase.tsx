import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, DatePicker, Dialog, Input, Select, Space, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { Empty, InfoGrid, Section } from '../../components/Detail'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { useWrite } from '../common'

type Channel = NonNullable<Schemas['CopyPurchaseOut']['purchase_channel']>
type Purchase = Schemas['CopyPurchaseOut']

export const CHANNEL: Record<Channel, string> = {
  ONLINE: '网店',
  STORE: '实体店',
  CROWDFUND: '众筹',
  SECONDHAND: '二手',
  GIFT: '赠送',
  OTHER: '其他'
}

/** 库存详情里的「采购」卡片（S17，GAM-16）：只在有 gam.catalog.manage 时渲染。 */
export function PurchaseSection({ copyId }: { copyId: string }) {
  const { data } = useQuery({
    queryKey: ['gam', 'purchase', copyId],
    queryFn: () => unwrap(api.GET('/api/v1/gam/copies/{copy_id}/purchase', { params: { path: { copy_id: copyId } } }))
  })
  const [editing, setEditing] = useState(false)
  if (!data) return null
  const known = data.purchase_price_fen !== null && data.purchase_price_fen !== undefined
  return (
    <Section
      title='采购'
      extra={
        <Button variant='text' onClick={() => setEditing(true)}>
          编辑
        </Button>
      }
    >
      {known || data.purchased_on || data.purchase_channel ? (
        <InfoGrid
          items={[
            ['采购价', known ? yuan(data.purchase_price_fen) : '未知'],
            ['采购日期', data.purchased_on ?? '—'],
            ['渠道', data.purchase_channel ? CHANNEL[data.purchase_channel] : '—']
          ]}
        />
      ) : (
        <Empty>还没有记录采购信息；记了采购价才能算回本</Empty>
      )}
      {editing && <PurchaseDialog copyIds={[copyId]} initial={data} onClose={() => setEditing(false)} />}
    </Section>
  )
}

/**
 * 设置采购信息。单盒：三项都按填写的保存，清空即"未知"。
 * 多盒：只改填了的项，没填的保持原样。
 */
export function PurchaseDialog({ copyIds, initial, onClose }: { copyIds: string[]; initial?: Purchase; onClose: () => void }) {
  const batch = !initial // 从列表多选进来：只改填了的项
  const [price, setPrice] = useState(initial?.purchase_price_fen != null ? fenToYuan(initial.purchase_price_fen) : '')
  const [day, setDay] = useState(initial?.purchased_on ?? '')
  const [channel, setChannel] = useState<Channel | ''>(initial?.purchase_channel ?? '')
  const fen = price.trim() ? yuanToFen(price) : null
  const bad = price.trim() !== '' && fen === null
  const save = useWrite(() => {
    const body: Schemas['CopyPurchaseIn'] = { copy_ids: copyIds }
    if (!batch || price.trim()) body.purchase_price_fen = fen
    if (!batch || day) body.purchased_on = day || null
    if (!batch || channel) body.purchase_channel = channel || null
    return unwrap(api.PUT('/api/v1/gam/copies/purchase', { body }))
  }, [['gam']])
  return (
    <Dialog
      visible
      header={batch ? `设置采购信息（${copyIds.length} 盒）` : '采购信息'}
      onClose={onClose}
      confirmBtn={{ content: '保存', disabled: bad, loading: save.isPending }}
      onConfirm={() => save.mutate(undefined, { onSuccess: onClose })}
    >
      <Space direction='vertical' style={{ width: '100%' }}>
        <Input label='采购价：' suffix='元' placeholder={batch ? '不填则不修改' : '不填表示未知'} value={price} status={bad ? 'error' : 'default'} onChange={(v) => setPrice(String(v))} />
        <DatePicker style={{ width: '100%' }} placeholder={batch ? '采购日期（不填则不修改）' : '采购日期'} value={day} clearable onChange={(v) => setDay(String(v ?? ''))} />
        <Select
          placeholder={batch ? '渠道（不选则不修改）' : '渠道'}
          clearable
          value={channel}
          options={Object.entries(CHANNEL).map(([value, label]) => ({ value, label }))}
          onChange={(v) => setChannel((v as Channel) ?? '')}
        />
        <Typography.Text theme='secondary'>赠送的填 0 元，和"未知"区分开。采购信息只有店长能看，不会出现在顾客端和店员端。</Typography.Text>
      </Space>
    </Dialog>
  )
}
