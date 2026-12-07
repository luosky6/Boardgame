import { Switch, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import HealthBadge from '@/components/HealthBadge'
import Icon from '@/components/Icon'
import type { IconName } from '@/components/Icon/paths'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { ROUTES, STAFF_TABS } from '@/routes'
import { homeOf, isManager, openAdmin, setMode } from '@/services/mode'
import { tablet, useRealtime, useUnread } from '@/services/notices'
import { ops } from '@/services/ops'
import { scanAndOpen } from '@/services/scanOpen'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'
import './index.scss'

/**
 * S-09 更多：扫一扫（后台登录、顾客身份码等）、预约与拼团管理（S7a、S7b）、租借管理（S12b）、消息中心（S8a：未读数）、
 * 常驻平板模式（S8a：新工单 / 异常响提示音，只存本机）、
 * 每日检查（进度）、交接班（待接班提示）、快速登记、我的工作记录（S8b）、切换到顾客模式。
 * S14d：扫一扫放最上，常用功能做成带待办数的宫格。
 */
export default function S09More() {
  usePageView('S-09')
  const { session, can } = useSession({ staff: true })
  const unread = useUnread(!!session?.staff)
  const [isTablet, setTablet] = useState(tablet.on())
  const [check, setCheck] = useState<string>()
  const [pending, setPending] = useState(false)
  const loadOps = () => {
    if (can('ops.checklist.run')) {
      ops
        .checklists()
        .then((ls) => {
          const done = ls.reduce((n, l) => n + l.done_count, 0)
          const all = ls.reduce((n, l) => n + l.items.length, 0)
          setCheck(all ? `${done}/${all}` : undefined)
        })
        .catch(() => undefined)
      ops
        .handovers()
        .then((hs) => setPending(hs.some((h) => h.status === 'PENDING')))
        .catch(() => undefined)
    }
  }
  useDidShow(loadOps)
  // 首次显示时会话可能还没加载完（can 都是 false），会话到了再拉一次
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(loadOps, [session])
  useRealtime(['handover'], loadOps)
  const items: { text: string; icon: IconName; url: string; badge?: string; show: boolean }[] = [
    { text: '消息中心', icon: 'bell', url: ROUTES.staff.S08Messages, badge: unread ? `${unread}` : undefined, show: true },
    { text: '预约与拼团', icon: 'people', url: ROUTES.staff.S10Reservations, show: can('rsv.manage') },
    { text: '每日检查', icon: 'list', url: ROUTES.staff.S11Checklist, badge: check, show: can('ops.checklist.run') },
    { text: '交接班', icon: 'refresh', url: ROUTES.staff.S12Handover, badge: pending ? '待接班' : undefined, show: can('ops.checklist.run') },
    { text: '快速登记', icon: 'plus', url: ROUTES.staff.S13Register, show: can('ops.register') },
    { text: '租借管理', icon: 'box', url: ROUTES.staff.S15Rentals, show: can('gam.rental') },
    { text: '配件检查', icon: 'search', url: ROUTES.staff.S16Inspections, show: true },
    { text: '我的工作记录', icon: 'clock', url: ROUTES.staff.S14Work, show: true }
  ]
  return (
    <View className='page s09'>
      <MessageBell />
      <Text className='page__title'>更多</Text>
      {session?.staff && (
        <View className='s09__me'>
          <View className='s09__avatar'>{session.staff.display_name.slice(0, 1)}</View>
          <View className='s09__who'>
            <Text className='s09__name'>{session.staff.display_name}</Text>
            <Text className='muted'>{session.staff.role_name}</Text>
          </View>
        </View>
      )}
      <View className='s09__scan' onClick={() => scanAndOpen(true)}>
        <Icon name='scan' size={28} />
        <View className='s09__scan-body'>
          <Text className='s09__scan-title'>扫一扫</Text>
          <Text className='s09__scan-sub'>后台登录码、顾客会员码、盒子码</Text>
        </View>
        <Icon name='chev' size={20} />
      </View>
      <View className='s09__grid'>
        {items
          .filter((i) => i.show)
          .map((i) => (
            <View key={i.text} className='s09__cell' onClick={() => nav.to(i.url)}>
              <View className='s09__cell-icon'>
                <Icon name={i.icon} size={24} />
                {i.badge && <Text className='s09__badge'>{i.badge}</Text>}
              </View>
              <Text>{i.text}</Text>
            </View>
          ))}
      </View>
      <View className='card'>
        <View className='row'>
          <Text>常驻平板模式</Text>
          <Switch
            checked={isTablet}
            onChange={(e) => {
              tablet.set(e.detail.value)
              setTablet(e.detail.value)
            }}
          />
        </View>
        <View className='muted'>店里常开的那台设备打开：有新工单或异常时响提示音。</View>
      </View>
      <View
        className='btn btn--ghost'
        onClick={() => {
          setMode('customer')
          nav.reLaunch(homeOf('customer'))
        }}
      >
        切换到顾客模式
      </View>
      {isManager(session?.staff) && (
        <View className='btn btn--primary' onClick={() => openAdmin()}>
          打开店长后台
        </View>
      )}
      <HealthBadge />
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S09More} />
    </View>
  )
}
