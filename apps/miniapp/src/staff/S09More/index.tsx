import { dictLabel } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import { useT } from '@/i18n'
import LangSwitch from '@/components/LangSwitch'
import Icon from '@/components/Icon'
import type { IconName } from '@/components/Icon/paths'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { ROUTES, STAFF_TABS } from '@/routes'
import { homeOf, isManager, setMode, switchMode } from '@/services/mode'
import { tablet, useRealtime, useUnread } from '@/services/notices'
import { ops } from '@/services/ops'
import { rentals } from '@/services/rentals'
import { assistantName, rules, type RuleGames } from '@/services/rules'
import { scanAndOpen } from '@/services/scanOpen'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'
import './index.scss'

interface Progress {
  kind: string
  done: number
  total: number
}

/**
 * S-09 更多：扫一扫（后台登录、顾客身份码等）、预约与拼团管理（S7a、S7b）、租借管理（S12b）、消息中心（S8a：未读数）、
 * 常驻平板模式（S8a：新工单 / 异常响提示音，只存本机）、
 * 每日检查（进度）、交接班（待接班提示）、快速登记、我的工作记录（S8b）、积分兑换核销（S18）、切换到顾客模式。
 * S14d：扫一扫放最上，常用功能做成带待办数的宫格。
 */
export default function S09More() {
  usePageView('S-09')
  const { t } = useT()
  const { session, can } = useSession({ staff: true })
  const unread = useUnread(!!session?.staff)
  const [isTablet, setTablet] = useState(tablet.on())
  // 每日检查进度存结构，显示时再翻译（切换语言立即生效）
  const [check, setCheck] = useState<{ done: true } | { cur: Progress; next?: Progress }>()
  const [pending, setPending] = useState(0)
  const [msg, setMsg] = useState<{ tickets: number; cases: number }>()
  const [rent, setRent] = useState<{ out: number; overdue: number }>()
  const [helper, setHelper] = useState<RuleGames>()
  const loadOps = () => {
    if (can('rul.ask')) rules.games().then(setHelper).catch(() => undefined)
    if (can('gam.rental')) {
      rentals
        .list('open')
        .then((rs) => setRent({ out: rs.filter((x) => x.status === 'ACTIVE' || x.status === 'OVERDUE').length, overdue: rs.filter((x) => x.status === 'OVERDUE').length }))
        .catch(() => undefined)
    }
    // 没有对应权限时接口 403，保留静态文案
    Promise.all([ops.tickets('open'), ops.exceptions('open')])
      .then(([tk, c]) => setMsg({ tickets: tk.length, cases: c.length }))
      .catch(() => undefined)
    if (can('ops.checklist.run')) {
      ops
        .checklists()
        .then((ls) => {
          // 定稿口径：当前阶段（第一个没做完的）进度 + 下一阶段；全部做完显示已完成
          const order = ['OPEN', 'DAILY', 'CLOSE']
          const lists = ls.filter((l) => l.items.length > 0).sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind))
          const at = lists.findIndex((l) => l.done_count < l.items.length)
          if (!lists.length) return setCheck(undefined)
          if (at < 0) return setCheck({ done: true })
          const cur = lists[at]
          const next = lists[at + 1]
          const prog = (l: typeof cur): Progress => ({ kind: l.kind, done: l.done_count, total: l.items.length })
          setCheck({ cur: prog(cur), next: next ? prog(next) : undefined })
        })
        .catch(() => undefined)
      ops
        .handovers()
        .then((hs) => setPending(hs.filter((h) => h.status === 'PENDING').length))
        .catch(() => undefined)
    }
  }
  useDidShow(loadOps)
  // 首次显示时会话可能还没加载完（can 都是 false），会话到了再拉一次
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(loadOps, [session])
  useRealtime(['handover'], loadOps)
  // 定稿 S-09：两列功能卡，图标 + 名称 + 一行状态；有待办时右上角挂标记
  const checkText = (() => {
    if (!check) return undefined
    if ('done' in check) return t('今天的检查都完成了')
    const parts = [`${dictLabel('ops.checklist_kind', check.cur.kind)} ${check.cur.done} / ${check.cur.total}`]
    const n = check.next
    if (n) parts.push(n.done ? `${dictLabel('ops.checklist_kind', n.kind)} ${n.done} / ${n.total}` : t('{{kind}}未开始', { kind: dictLabel('ops.checklist_kind', n.kind) }))
    return parts.join(' · ')
  })()
  const items: { text: string; icon: IconName; url: string; sub: string; badge?: string; show: boolean }[] = [
    { text: t('每日检查'), icon: 'check', url: ROUTES.staff.S11Checklist, sub: checkText ?? t('开店、闭店检查'), show: can('ops.checklist.run') },
    { text: t('交接班'), icon: 'refresh', url: ROUTES.staff.S12Handover, sub: pending ? t('待接班 {{n}} 条', { n: pending }) : t('交班、接班'), badge: pending ? t('待接班') : undefined, show: can('ops.checklist.run') },
    { text: t('预约与拼团'), icon: 'clock', url: ROUTES.staff.S10Reservations, sub: t('今天的预约和拼团'), show: can('rsv.manage') },
    { text: t('租借管理'), icon: 'box', url: ROUTES.staff.S15Rentals, sub: rent ? t('在外 {{n}} 盒', { n: rent.out }) : t('租出、归还、逾期'), badge: rent?.overdue ? t('逾期 {{n}}', { n: rent.overdue }) : undefined, show: can('gam.rental') },
    { text: t('积分兑换核销'), icon: 'star', url: ROUTES.staff.S17Redeem, sub: t('顾客出示兑换码'), show: can('mbr.points.redeem') },
    { text: t('配件检查'), icon: 'list', url: ROUTES.staff.S16Inspections, sub: t('归还后清点配件'), show: true },
    { text: t('消息中心'), icon: 'bell', url: ROUTES.staff.S08Messages, sub: msg ? t('工单 {{tickets}} · 异常 {{cases}}', { tickets: msg.tickets, cases: msg.cases }) : unread ? t('{{n}} 条未读', { n: unread }) : t('工单与异常'), badge: msg ? (msg.tickets + msg.cases ? `${msg.tickets + msg.cases}` : undefined) : unread ? `${unread}` : undefined, show: true },
    { text: assistantName(helper?.assistant_name), icon: 'book', url: ROUTES.staff.S18Rules, sub: t('规则速查，附页码'), show: !!helper?.games.length },
    { text: t('快速登记'), icon: 'plus', url: ROUTES.staff.S13Register, sub: t('满桌被拒、想玩没有'), show: can('ops.register') },
    { text: t('我的工作记录'), icon: 'chart', url: ROUTES.staff.S14Work, sub: t('工单、检查、交接'), show: true }
  ]
  return (
    <View className='page s09'>
      <MessageBell />
      <View className='s09__head'>
        <Text className='page__title'>{t('更多')}</Text>
      </View>
      <View className='s09__scan' onClick={() => scanAndOpen(true)}>
        <View className='s09__scan-icon'>
          <Icon name='scan' size={40} />
        </View>
        <View className='s09__scan-body'>
          <Text className='s09__scan-title'>{t('扫一扫')}</Text>
          <Text className='s09__scan-sub'>{t('后台登录码、顾客会员码、盒子码')}</Text>
        </View>
      </View>
      <View className='s09__grid'>
        {items
          .filter((i) => i.show)
          .map((i) => (
            <View key={i.text} className='s09__cell' onClick={() => nav.to(i.url)}>
              <View className='s09__cell-icon'>
                <Icon name={i.icon} size={44} />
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
            <Text>{t('常驻平板模式')}</Text>
            <Text className='s09__row-sub'>{t('新工单 / 异常响提示音，只存本机')}</Text>
          </View>
          <View
            className={`s09__switch ${isTablet ? 's09__switch--on' : ''}`}
            onClick={() => {
              tablet.set(!isTablet)
              setTablet(!isTablet)
            }}
          >
            <View className='s09__switch-knob' />
          </View>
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
            <Text>{t('切换到顾客模式')}</Text>
          </View>
        </View>
        {isManager(session?.staff) && (
          <View className='s09__row' onClick={() => switchMode('manager')}>
            <Icon name='chart' size={36} />
            <View className='s09__row-body'>
              <Text>{t('切换到店长模式')}</Text>
            </View>
          </View>
        )}
        <LangSwitch className='s09__row' textClassName='s09__row-body' />
      </View>
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S09More} />
    </View>
  )
}
