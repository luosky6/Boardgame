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
  // 定稿 S-09：两列功能卡，图标 + 名称 + 一行状态；有待办时右上角挂标记
  const items: { text: string; icon: IconName; url: string; sub: string; badge?: string; show: boolean }[] = [
    { text: '每日检查', icon: 'check', url: ROUTES.staff.S11Checklist, sub: check ? `已完成 ${check}` : '开店、闭店检查', show: can('ops.checklist.run') },
    { text: '交接班', icon: 'refresh', url: ROUTES.staff.S12Handover, sub: pending ? '有待接班' : '交班、接班', badge: pending ? '待接' : undefined, show: can('ops.checklist.run') },
    { text: '预约与拼团', icon: 'clock', url: ROUTES.staff.S10Reservations, sub: '今天的预约和拼团', show: can('rsv.manage') },
    { text: '租借管理', icon: 'box', url: ROUTES.staff.S15Rentals, sub: '租出、归还、逾期', show: can('gam.rental') },
    { text: '配件检查', icon: 'list', url: ROUTES.staff.S16Inspections, sub: '归还后清点配件', show: true },
    { text: '消息中心', icon: 'bell', url: ROUTES.staff.S08Messages, sub: unread ? `${unread} 条未读` : '工单与异常', badge: unread ? `${unread}` : undefined, show: true },
    { text: '快速登记', icon: 'plus', url: ROUTES.staff.S13Register, sub: '满桌被拒、想玩没有', show: can('ops.register') },
    { text: '我的工作记录', icon: 'chart', url: ROUTES.staff.S14Work, sub: '工单、检查、交接', show: true }
  ]
  return (
    <View className='page s09'>
      <View className='s09__head'>
        <Text className='page__title'>更多</Text>
        {session?.staff && (
          <Text className='muted s09__who'>
            {session.staff.role_name} {session.staff.display_name}
          </Text>
        )}
      </View>
      <View className='s09__scan' onClick={() => scanAndOpen(true)}>
        <View className='s09__scan-icon'>
          <Icon name='scan' size={40} />
        </View>
        <View className='s09__scan-body'>
          <Text className='s09__scan-title'>扫一扫</Text>
          <Text className='s09__scan-sub'>后台登录码、顾客会员码、盒子码</Text>
        </View>
      </View>
      <View className='s09__grid'>
        {items
          .filter((i) => i.show)
          .map((i) => (
            <View key={i.text} className='s09__cell' onClick={() => nav.to(i.url)}>
              <View className='s09__cell-icon'>
                <Icon name={i.icon} size={36} />
              </View>
              {i.badge && <Text className='s09__badge'>{i.badge}</Text>}
              <Text className='s09__cell-title'>{i.text}</Text>
              <Text className='s09__cell-sub'>{i.sub}</Text>
            </View>
          ))}
      </View>
      <View className='s09__list'>
        <View className='s09__row'>
          <Icon name='bell' size={36} />
          <View className='s09__row-body'>
            <Text>常驻平板模式</Text>
            <Text className='s09__row-sub'>新工单 / 异常响提示音，只存本机</Text>
          </View>
          <Switch
            checked={isTablet}
            color='#16794C'
            onChange={(e) => {
              tablet.set(e.detail.value)
              setTablet(e.detail.value)
            }}
          />
        </View>
        <View
          className='s09__row'
          onClick={() => {
            setMode('customer')
            nav.reLaunch(homeOf('customer'))
          }}
        >
          <Icon name='user' size={36} />
          <View className='s09__row-body'>
            <Text>切换到顾客模式</Text>
          </View>
        </View>
        {isManager(session?.staff) && (
          <View className='s09__row' onClick={() => openAdmin()}>
            <Icon name='home' size={36} />
            <View className='s09__row-body'>
              <Text>打开店长后台</Text>
            </View>
          </View>
        )}
      </View>
      <HealthBadge />
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S09More} />
    </View>
  )
}
