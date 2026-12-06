import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { toast } from '@/adapters'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { dayText } from '@/services/timer'
import { txn, type Coupon } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'

/** 券的优惠说明（C-07、C-16 共用） */
export function couponText(c: Pick<Coupon, 'kind' | 'config'>): string {
  const cfg = c.config as Record<string, number | undefined>
  if (c.kind === 'AMOUNT_OFF') return cfg.threshold_fen ? `时长费满 ${yuan(cfg.threshold_fen)} 减 ${yuan(cfg.off_fen ?? 0)}` : `时长费减 ${yuan(cfg.off_fen ?? 0)}`
  if (c.kind === 'PERCENT_OFF') return `时长费 ${(cfg.pay_pct ?? 100) / 10} 折` + (cfg.max_off_fen ? `，最多减 ${yuan(cfg.max_off_fen)}` : '')
  return `抵扣 ${cfg.hours ?? 0} 小时时长费`
}

const GROUPS: [string, (c: Coupon) => boolean][] = [
  ['可用', (c) => (c.status === 'AVAILABLE' || c.status === 'LOCKED') && !c.expired],
  ['已使用', (c) => c.status === 'USED'],
  ['已过期', (c) => c.expired]
]

/** C-16 我的优惠券（S10a spec §4.1）：结账时自动选最划算的一张，也可以在支付页换。 */
export default function C16Coupons() {
  usePageView('C-16')
  const [list, setList] = useState<Coupon[]>()
  useDidShow(() => {
    txn
      .myCoupons()
      .then(setList)
      .catch((e) => toast(errorText(e)))
  })
  if (!list) return <View className='page muted'>加载中…</View>
  return (
    <View className='page'>
      <Text className='page__title'>我的优惠券</Text>
      {list.length === 0 && <View className='card muted'>还没有优惠券</View>}
      {GROUPS.map(([title, match]) => {
        const items = list.filter(match)
        if (!items.length) return null
        return (
          <View key={title} className='card'>
            <Text className='card__title'>
              {title}（{items.length}）
            </Text>
            {items.map((c) => (
              <View key={c.id} className={title === '可用' ? '' : 'muted'}>
                <View className='row'>
                  <Text>{c.name}</Text>
                  <Text className='muted'>{c.status === 'LOCKED' ? '结账中' : title === '可用' ? `${dayText(c.expires_at)} 到期` : ''}</Text>
                </View>
                <Text className='muted'>
                  {couponText(c)}
                  {c.stackable ? '' : '；不与会员权益、店内活动同享'}
                </Text>
              </View>
            ))}
          </View>
        )
      })}
      <Text className='muted'>优惠券只用于时长费。结账时系统自动帮你选最划算的一张，也可以在支付页换券或不用券。</Text>
    </View>
  )
}
