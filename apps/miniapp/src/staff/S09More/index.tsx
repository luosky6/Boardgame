import { Button, Switch, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import HealthBadge from '@/components/HealthBadge'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { ROUTES, STAFF_TABS } from '@/routes'
import { homeOf, setMode } from '@/services/mode'
import { tablet, useRealtime, useUnread } from '@/services/notices'
import { ops } from '@/services/ops'
import { scanAndOpen } from '@/services/scanOpen'
import { usePageView } from '@/hooks/usePageView'

/**
 * S-09 更多：扫一扫（后台登录、顾客身份码等）、预约与拼团管理（S7a、S7b）、租借管理（S12b）、消息中心（S8a：未读数）、
 * 常驻平板模式（S8a：新工单 / 异常响提示音，只存本机）、
 * 每日检查（进度）、交接班（待接班提示）、快速登记、我的工作记录（S8b）、切换到顾客模式。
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
  return (
    <View className='page'>
      <View className='page__title'>
        <Text>更多</Text>
      </View>
      {session?.staff && (
        <View className='card'>
          <Text>
            {session.staff.display_name} · {session.staff.role_name}
          </Text>
          <View className='muted'>
            <Text>扫后台的登录二维码可以登录店长后台；扫顾客的身份码可以识别顾客。</Text>
          </View>
        </View>
      )}
      <View className='actions'>
        <Button type='primary' onClick={() => scanAndOpen(true)}>
          扫一扫
        </Button>
        {can('rsv.manage') && <Button onClick={() => nav.to(ROUTES.staff.S10Reservations)}>预约与拼团</Button>}
        {can('gam.rental') && <Button onClick={() => nav.to(ROUTES.staff.S15Rentals)}>租借管理</Button>}
        <Button onClick={() => nav.to(ROUTES.staff.S16Inspections)}>配件检查</Button>
        {can('ops.checklist.run') && <Button onClick={() => nav.to(ROUTES.staff.S11Checklist)}>{check ? `每日检查（${check}）` : '每日检查'}</Button>}
        {can('ops.checklist.run') && <Button onClick={() => nav.to(ROUTES.staff.S12Handover)}>{pending ? '交接班（待接班）' : '交接班'}</Button>}
        {can('ops.register') && <Button onClick={() => nav.to(ROUTES.staff.S13Register)}>快速登记</Button>}
        <Button onClick={() => nav.to(ROUTES.staff.S14Work)}>我的工作记录</Button>
        <Button onClick={() => nav.to(ROUTES.staff.S08Messages)}>{unread ? `消息中心（${unread} 条未读）` : '消息中心'}</Button>
        <Button
          onClick={() => {
            setMode('customer')
            nav.reLaunch(homeOf('customer'))
          }}
        >
          切换到顾客模式
        </Button>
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
        <View className='muted'>
          <Text>店里常开的那台设备打开：有新工单或异常时响提示音。</Text>
        </View>
      </View>
      <HealthBadge />
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S09More} />
    </View>
  )
}
