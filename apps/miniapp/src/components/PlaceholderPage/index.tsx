import { Button, Text, View } from '@tarojs/components'
import type { ReactNode } from 'react'
import { nav } from '@/adapters'
import { useSession } from '@/hooks/useSession'
import { CUSTOMER_TABS, ROUTES, STAFF_TABS } from '@/routes'
import { useT } from '@/i18n'
import { homeOf, setMode, type Mode } from '@/services/mode'
import HealthBadge from '../HealthBadge'
import TabBar from '../TabBar'

interface Props {
  mode: Mode
  /** IA 页面编号，如 C-01 */
  pageId: string
  title: string
  url: string
  children?: ReactNode
}

/** 占位页：页面编号、标题、模式切换。各切片再替换成真实内容。需要登录；店员页需要店员身份。 */
export default function PlaceholderPage({ mode, pageId, title, url, children }: Props) {
  const { t } = useT()
  const { session } = useSession({ staff: mode === 'staff' })
  const other: Mode = mode === 'customer' ? 'staff' : 'customer'
  const switchMode = () => {
    setMode(other)
    nav.reLaunch(homeOf(other))
  }
  return (
    <View className='page'>
      <View className='page__title'>
        <Text>
          {pageId} {title}
        </Text>
      </View>
      <View className='page__hint'>
        <Text>{t('占位页，内容在后续切片实现。')}</Text>
      </View>
      <HealthBadge />
      {children}
      {mode === 'staff' && (
        <Button size='mini' onClick={() => nav.to(ROUTES.staff.S08Messages)}>
          {t('消息中心')}
        </Button>
      )}
      {session?.staff && (
        <Button size='mini' onClick={switchMode}>
          {t('切换到{{mode}}模式', { mode: other === 'staff' ? t('店员') : t('顾客') })}
        </Button>
      )}
      <TabBar tabs={mode === 'staff' ? STAFF_TABS : CUSTOMER_TABS} current={url} />
    </View>
  )
}
