import { View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav, toast, track } from '@/adapters'
import ReservationForm, { type FormValues } from '@/components/ReservationForm'
import { useSession } from '@/hooks/useSession'
import { useT } from '@/i18n'
import { usePageView } from '@/hooks/usePageView'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { rsv, timeChange, type Reservation, type RsvSettings } from '@/services/rsv'

/**
 * 新建 / 修改预约（C-10 子页，S14c）：整页表单，底部固定提交条。`?id=` 为修改自己的预约。
 * 新建时可带 `?date=YYYY-MM-DD&time=HH:MM&size=4` 预填（S27b 门店助手卡片），用户仍可改。
 */
export default function ReserveNew() {
  usePageView('ReserveNew')
  const { t } = useT()
  const { params } = useRouter()
  const id = params.id
  const { session } = useSession()
  const [settings, setSettings] = useState<RsvSettings>()
  const [initial, setInitial] = useState<Reservation>()
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!session) return
    ;(async () => {
      try {
        const [s, mine] = await Promise.all([rsv.settings(), id ? rsv.mine() : Promise.resolve([])])
        setSettings(s)
        if (id) setInitial(mine.find((r) => r.id === id))
        else track.track('reservation_start')
      } catch (e) {
        toast(errorText(e))
      }
    })()
  }, [session, id])

  const submit = async (v: FormValues) => {
    setBusy(true)
    try {
      const r = initial
        ? await rsv.update(initial.id, {
            version: initial.version,
            ...timeChange(initial, v),
            party_size: v.party_size,
            wish_title_ids: v.wish_title_ids,
            clear_table: false
          })
        : await rsv.create({ start_at: v.start_at, minutes: v.minutes, party_size: v.party_size, wish_title_ids: v.wish_title_ids })
      toast(initial ? t('已修改') : t('已预约'))
      if (r.deposit_pay_code) nav.redirect(`${ROUTES.customer.C07Pay}?code=${r.deposit_pay_code}`)
      else nav.backOr(ROUTES.customer.C10Party)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const ready = settings && (!id || initial)
  return (
    <View className='page page--with-bar'>
      {ready && (
        <ReservationForm
          page
          key={initial?.id ?? 'new'}
          settings={settings}
          initial={initial}
          busy={busy}
          submitText={initial ? t('保存修改') : t('提交预约')}
          onSubmit={submit}
          preset={{ day: params.date, time: params.time, party: params.size ? Number(params.size) : undefined }}
        />
      )}
    </View>
  )
}
