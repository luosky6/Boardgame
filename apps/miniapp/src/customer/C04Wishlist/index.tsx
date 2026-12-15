import { Button, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { nav, toast, track } from '@/adapters'
import { useSession } from '@/hooks/useSession'
import { usePageView } from '@/hooks/usePageView'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { gam, type Wish } from '@/services/games'

/** C-04 想玩清单（S10b，GAM-12）：没有在架的桌游有货时提醒一次（同一款 24 小时内最多一次）。 */
export default function C04Wishlist() {
  usePageView('C-04')
  const { t } = useT()
  const { session } = useSession()
  const [list, setList] = useState<Wish[]>()
  useDidShow(() => {
    gam
      .wishlist()
      .then(setList)
      .catch((e) => toast(errorText(e)))
  })
  const remove = async (w: Wish) => {
    try {
      await gam.unwish(w.title_id)
      track.track('wishlist_toggle', { title_id: w.title_id, on: false })
      setList((l) => l?.filter((x) => x.title_id !== w.title_id))
    } catch (e) {
      toast(errorText(e))
    }
  }
  if (!session || !list) return <View className='page muted'>{t('加载中…')}</View>
  return (
    <View className='page'>
      <View className='muted'>
        <Text>{t('没有在架的桌游，有人归还后会提醒你一次。')}</Text>
      </View>
      {list.length === 0 && (
        <View className='card center muted'>
          <Text>{t('还没有想玩的桌游，去桌游库看看')}</Text>
          <Button size='mini' onClick={() => nav.to(ROUTES.customer.C02Games)}>
            {t('去桌游库')}
          </Button>
        </View>
      )}
      {list.map((w) => (
        <View key={w.title_id} className='card'>
          <View className='row'>
            <Text className='card__title' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${w.title_id}`)}>
              {w.name} ›
            </Text>
            <Text className={w.available > 0 ? '' : 'muted'}>{w.available > 0 ? t('{{n}} 盒可用', { n: w.available }) : t('暂无可用')}</Text>
          </View>
          <Button size='mini' onClick={() => remove(w)}>
            {t('移除')}
          </Button>
        </View>
      ))}
    </View>
  )
}
