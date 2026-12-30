import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useEffect, useState } from 'react'
import { nav } from '@/adapters'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { yuan } from '@/services/money'
import { pendingOf, staffPending, type StaffPending } from '@/services/pending'
import { actText, type OrderAct } from '@/services/pendingText'
import { seatName, ses, type BoardTable, type RegisterBody } from '@/services/ses'
import { sinceText } from '@/services/timer'
import { txn, type Order } from '@/services/txn'

/** 列表在柜台上容易被旁人看到，团购券码只写后四位 */
const brief = (a: OrderAct) => actText(a.act === 'VOUCHER' ? { ...a, data: { ...a.data, code: `…${a.data.code.slice(-4)}` } } : a)

/**
 * 店员没收到结果的操作（S52 spec §2）：只负责找到原处，确认结果和不再提交都在原来的页面做。
 * 订单号、桌号从后台读取；读不到时仍显示操作内容，仍能点开。
 */
export default function PendingList({ userId }: { userId: string }) {
  const { t } = useT()
  const [orders, setOrders] = useState<Record<string, Order>>({})
  const [tables, setTables] = useState<BoardTable[]>([])
  const items = staffPending(pendingOf(userId))

  const load = useCallback(() => {
    const now = staffPending(pendingOf(userId))
    for (const { id } of now.filter((x) => x.kind === 'order')) {
      txn.order(id).then((o) => setOrders((all) => ({ ...all, [id]: o })), () => undefined)
    }
    if (now.some((x) => x.kind !== 'order')) ses.board().then((b) => setTables(b.tables), () => undefined)
  }, [userId])
  useEffect(load, [load]) // 登录信息晚于页面显示时，useDidShow 不会触发
  useDidShow(load)

  if (!items.length) return null

  const view = ({ kind, id, record }: StaffPending): { title: string; where: string; url: string } => {
    if (kind === 'order') {
      const o = orders[id]
      return {
        title: brief(record.body as OrderAct),
        where: o ? `${o.code} · ${t('待收 {{amount}}', { amount: yuan(o.due_fen) })}` : t('订单'),
        url: `${ROUTES.staff.S07Checkout}?order=${id}`
      }
    }
    if (kind === 'register') {
      const tb = tables.find((x) => x.table_id === id)
      return {
        title: t('登记 {{count}} 位', { count: (record.body as RegisterBody).count }),
        where: tb?.code ?? t('入桌登记'),
        url: `${ROUTES.staff.S02Register}?table_id=${id}${tb ? `&code=${tb.code}&capacity=${tb.capacity}` : ''}`
      }
    }
    const tb = tables.find((x) => x.seats.some((s) => s.id === id))
    const seat = tb?.seats.find((s) => s.id === id)
    return {
      title: (record.body as { text: string }).text,
      where: tb && seat ? `${tb.code} · ${seatName(seat)}` : t('代点单'),
      url: `${ROUTES.staff.S10Order}?seat=${id}${seat ? `&label=${encodeURIComponent(seatName(seat))}` : ''}`
    }
  }

  return (
    <>
      <View className='group'>
        <Text>{t('收款核对 · {{n}} 项没有收到结果', { n: items.length })}</Text>
      </View>
      <View className='list'>
        {items.map((x) => {
          const v = view(x)
          return (
            <View key={x.record.op} className='list__row' onClick={() => nav.to(v.url)}>
              <View className='list__main'>
                <Text className='list__title'>{v.title}</Text>
                <Text className='muted'>
                  {v.where} · {t('{{time}} 提交', { time: sinceText(x.record.at, Date.now()) })}
                </Text>
              </View>
              <Text className='tag tag--warning'>{t('去核对')}</Text>
            </View>
          )
        })}
      </View>
      <View className='note' style={{ marginTop: '8px' }}>
        <Text>{t('这些操作可能已经生效，核对之前不要重复收款或重复登记。只列出你在这台设备上提交的操作。')}</Text>
      </View>
    </>
  )
}
