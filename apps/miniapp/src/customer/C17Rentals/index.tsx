import { dictLabel } from '@boardgame/labels'
import { Button, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { nav, toast } from '@/adapters'
import { fmtDateTime, useT } from '@/i18n'
import { usePageView } from '@/hooks/usePageView'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { depositText, isOpen, rentals, type Rental } from '@/services/rentals'

const fmt = (iso?: string | null) => (iso ? fmtDateTime(iso) : '—')

/** C-17 我的租借（S12b spec §4.6）：未结束的和最近 90 天的；押金或费用待付时去 C-07 支付。租出、归还都在店里由店员办理。 */
export default function C17Rentals() {
  usePageView('C-17')
  const { t } = useT()
  const [list, setList] = useState<Rental[]>()
  useDidShow(() => {
    rentals
      .mine()
      .then(setList)
      .catch((e) => toast(errorText(e)))
  })
  if (!list) return <View className='page muted'>{t('加载中…')}</View>
  const pay = (code: string) => nav.to(`${ROUTES.customer.C07Pay}?code=${code}`)
  return (
    <View className='page'>
      {list.length === 0 && <View className='card muted'>{t('还没有租借记录。想把桌游带回家玩，可以在店里找店员办理。')}</View>}
      {list.map((r) => (
        <View key={r.id} className={isOpen(r) ? 'card' : 'card muted'}>
          <View className='row'>
            <Text className='card__title'>{r.title_name}</Text>
            <Text className={r.status === 'OVERDUE' ? 'error' : ''}>{dictLabel('gam.rental_status', r.status)}</Text>
          </View>
          <View className='row'>
            <Text>{t('租出')}</Text>
            <Text>{fmt(r.started_at ?? r.rented_at)}</Text>
          </View>
          {isOpen(r) && r.due_at && (
            <View className='row'>
              <Text>{t('请在此前归还')}</Text>
              <Text className={r.status === 'OVERDUE' ? 'error' : ''}>{fmt(r.due_at)}</Text>
            </View>
          )}
          {r.returned_at && (
            <View className='row'>
              <Text>{t('归还')}</Text>
              <Text>
                {fmt(r.returned_at)} {r.condition ? dictLabel('gam.condition', r.condition) : ''}
              </Text>
            </View>
          )}
          <View className='row'>
            <Text>{t('押金')}</Text>
            <Text>
              {r.deposit_fen ? `${yuan(r.deposit_fen)} ` : ''}
              {depositText(r)}
            </Text>
          </View>
          {r.rent_fen + r.overdue_fen + r.damage_fen > 0 && (
            <View className='row'>
              <Text>{t('费用')}</Text>
              <Text>
                {yuan(r.rent_fen + r.overdue_fen + r.damage_fen)} {r.fee_status === 'PAID' ? t('已付') : t('待付')}
              </Text>
            </View>
          )}
          {r.deposit_pay_code && (
            <Button size='mini' type='primary' onClick={() => pay(r.deposit_pay_code!)}>
              {t('支付押金')}
            </Button>
          )}
          {r.fee_pay_code && (
            <Button size='mini' type='primary' onClick={() => pay(r.fee_pay_code!)}>
              {t('支付费用')}
            </Button>
          )}
        </View>
      ))}
    </View>
  )
}
