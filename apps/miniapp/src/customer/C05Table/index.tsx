import { dictLabel } from '@boardgame/labels'
import { Button, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useState } from 'react'
import { confirm, nav, toast, track } from '@/adapters'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { ApiError, errorText } from '@/services/api'
import { ses, type TableEntry } from '@/services/ses'
import { clockText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import { scanEntry, useScanOpen } from '@/hooks/useScanOpen'

/**
 * C-05 桌位页（S4 spec §4.3）：扫桌位二维码或碰 NFC 打开（参数 token）。只打开页面，不触发任何操作（硬性规则 7）。
 * 未开台：请联系店员；已开台未登录：先登录；已登录：按店员告诉的访客编号选"就是我"绑定；已在本桌：进入 C-06。
 */
export default function C05Table() {
  const { t } = useT()
  const { params } = useRouter()
  const token = params.token ?? ''
  usePageView('C-05', undefined, token ? scanEntry(params.via) : 'direct')
  useScanOpen('C-05', 'table', !!token, scanEntry(params.via))
  const [entry, setEntry] = useState<TableEntry>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = async () => {
    if (!token) return setError(t('链接不完整，请重新扫码'))
    try {
      const e = await ses.entry(token)
      if (e.my_seat && e.my_seat.table_id === e.table_id) {
        nav.redirect(ROUTES.customer.C06Play)
        return
      }
      setEntry(e)
    } catch (e) {
      if (e instanceof ApiError && e.status === 410) setError(t('标签已失效，请联系店员'))
      else if (e instanceof ApiError && e.status === 404) setError(t('无效的桌位码，请联系店员'))
      else setError(errorText(e))
    }
  }
  useDidShow(() => {
    load()
  })

  const login = () => {
    const back = `${ROUTES.customer.C05Table}?token=${encodeURIComponent(token)}`
    nav.to(`${ROUTES.customer.C15Login}?next=${encodeURIComponent(back)}`)
  }

  const bind = async (seatId: string, label: string) => {
    if (!(await confirm(t('就是我'), t('确认 {{label}} 是你？绑定后计时从店员登记时算起。', { label })))) return
    track.track('bind_confirm_click')
    setBusy(true)
    try {
      await ses.bindSelf(token, seatId)
      toast(t('已绑定'))
      nav.redirect(ROUTES.customer.C06Play)
    } catch (e) {
      toast(errorText(e))
      await load()
    } finally {
      setBusy(false)
    }
  }

  const maintenance = entry?.service_status === 'MAINTENANCE'
  return (
    <View className='page'>
      {error && (
        <View className='card center'>
          <Text className='error'>{error}</Text>
        </View>
      )}
      {entry && (
        <View className='card'>
          <View className='page__title'>
            <Text>
              {entry.table_code}
              {entry.table_name ? ` · ${entry.table_name}` : ''}
            </Text>
          </View>
          <View className='row'>
            <Text>{t('桌型')}</Text>
            <Text>
              {entry.table_type_name} · {t('{{count}} 人', { count: entry.capacity })}
            </Text>
          </View>
          <View className='row'>
            <Text>{t('状态')}</Text>
            <Text>{maintenance ? t('暂停使用') : entry.occupied ? t('已开台') : dictLabel('str.floor_status', 'FREE')}</Text>
          </View>
          {maintenance && <Text className='muted'>{t('这张桌暂时停用，请联系店员安排其他桌位。')}</Text>}
          {!maintenance && !entry.occupied && <Text className='muted'>{t('还没开台，请联系店员登记入桌。')}</Text>}
          {entry.my_seat && entry.my_seat.table_id !== entry.table_id && (
            <Text className='muted'>{t('你正在 {{code}} 计时，如需换桌请联系店员。', { code: entry.my_seat.table_code })}</Text>
          )}
        </View>
      )}
      {entry?.occupied && !entry.logged_in && (
        <View className='card'>
          <Text className='muted'>{t('登录后可以按访客编号绑定自己的计时（可选，不绑定也能正常游玩）。')}</Text>
          <Button type='primary' onClick={login}>
            {t('登录并绑定我的计时')}
          </Button>
        </View>
      )}
      {entry?.occupied && entry.logged_in && !entry.my_seat && (
        <View className='card'>
          <Text className='card__title'>{t('选择你的访客编号')}</Text>
          <Text className='muted'>{t('编号请问店员；绑定后可以在“游玩中心”查看自己的计时。')}</Text>
          {(entry.visitors ?? []).map((v) => (
            <View key={v.seat_id} className='row'>
              <Text>
                {t('{{label}} · {{time}} 开始', { label: v.label, time: clockText(v.started_at) })}
              </Text>
              <Button size='mini' type='primary' loading={busy || undefined} onClick={() => bind(v.seat_id, v.label)}>
                {t('就是我')}
              </Button>
            </View>
          ))}
          {!(entry.visitors ?? []).length && <Text className='muted'>{t('本桌没有待绑定的访客，请联系店员。')}</Text>}
        </View>
      )}
      <Button size='mini' onClick={() => nav.reLaunch(ROUTES.entry)}>
        {t('返回首页')}
      </Button>
    </View>
  )
}
