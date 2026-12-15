import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { toast } from '@/adapters'
import { useT } from '@/i18n'
import { errorText } from '@/services/api'
import { N_, t } from '@boardgame/i18n'
import { yuan } from '@/services/money'
import { dayText } from '@/services/timer'
import { txn, type Coupon } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'

/** 券的优惠说明（C-07、C-16 共用） */
export function couponText(c: Pick<Coupon, 'kind' | 'config'>): string {
  const cfg = c.config as Record<string, number | undefined>
  if (c.kind === 'AMOUNT_OFF') return cfg.threshold_fen ? t('时长费满 {{threshold}} 减 {{off}}', { threshold: yuan(cfg.threshold_fen), off: yuan(cfg.off_fen ?? 0) }) : t('时长费减 {{off}}', { off: yuan(cfg.off_fen ?? 0) })
  if (c.kind === 'PERCENT_OFF') return t('时长费 {{pct}} 折', { pct: (cfg.pay_pct ?? 100) / 10 }) + (cfg.max_off_fen ? t('，最多减 {{off}}', { off: yuan(cfg.max_off_fen) }) : '')
  return t('抵扣 {{hours}} 小时时长费', { hours: cfg.hours ?? 0 })
}

const AVAILABLE = N_('可用')
const GROUPS: [string, (c: Coupon) => boolean][] = [
  [AVAILABLE, (c) => (c.status === 'AVAILABLE' || c.status === 'LOCKED') && !c.expired],
  [N_('已使用'), (c) => c.status === 'USED'],
  [N_('已过期'), (c) => c.expired]
]

/** C-16 我的优惠券（S10a spec §4.1）：结账时自动选最划算的一张，也可以在支付页换。 */
export default function C16Coupons() {
  usePageView('C-16')
  useT() // 订阅语言切换
  const [list, setList] = useState<Coupon[]>()
  useDidShow(() => {
    txn
      .myCoupons()
      .then(setList)
      .catch((e) => toast(errorText(e)))
  })
  if (!list) return <View className='page muted'>{t('加载中…')}</View>
  return (
    <View className='page'>
      {list.length === 0 && <View className='card muted'>{t('还没有优惠券')}</View>}
      {GROUPS.map(([title, match]) => {
        const items = list.filter(match)
        if (!items.length) return null
        return (
          <View key={title} className='card'>
            <Text className='card__title'>
              {t('{{title}}（{{n}}）', { title: t(title), n: items.length })}
            </Text>
            {items.map((c) => (
              <View key={c.id} className={title === AVAILABLE ? '' : 'muted'}>
                <View className='row'>
                  <Text>{c.name}</Text>
                  <Text className='muted'>{c.status === 'LOCKED' ? t('结账中') : title === AVAILABLE ? t('{{day}} 到期', { day: dayText(c.expires_at) }) : ''}</Text>
                </View>
                <Text className='muted'>
                  {couponText(c)}
                  {c.stackable ? '' : t('；不与会员权益、店内活动同享')}
                </Text>
              </View>
            ))}
          </View>
        )
      })}
      <Text className='muted'>{t('优惠券只用于时长费。结账时系统自动帮你选最划算的一张，也可以在支付页换券或不用券。')}</Text>
    </View>
  )
}
