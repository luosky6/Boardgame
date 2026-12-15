import { View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { nav, toast } from '@/adapters'
import PartyForm from '@/components/PartyForm'
import { useSession } from '@/hooks/useSession'
import { useT } from '@/i18n'
import { usePageView } from '@/hooks/usePageView'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { party as partyApi, rsv, type PartyIn, type RsvSettings } from '@/services/rsv'

/** 发起拼团（C-10 子页，S14c）：整页表单，发起成功后进拼团详情。 */
export default function PartyNew() {
  usePageView('PartyNew')
  const { t } = useT()
  const { session } = useSession()
  const [settings, setSettings] = useState<RsvSettings>()
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (session) rsv.settings().then(setSettings, (e) => toast(errorText(e)))
  }, [session])

  const submit = async (v: PartyIn) => {
    setBusy(true)
    try {
      const p = await partyApi.create(v)
      toast(t('已发起'))
      nav.redirect(`${ROUTES.customer.PartyDetail}?id=${p.id}`)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return <View className='page page--with-bar'>{settings && <PartyForm settings={settings} busy={busy} onSubmit={submit} />}</View>
}
