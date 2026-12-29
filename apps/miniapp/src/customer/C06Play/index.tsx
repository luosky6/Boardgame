import { dictLabel } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { confirm, nav, toast, track } from '@/adapters'
import Elapsed from '@/components/Elapsed'
import Icon from '@/components/Icon'
import type { IconName } from '@/components/Icon/paths'
import { useSession } from '@/hooks/useSession'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { placement, type MyTableGames } from '@/services/games'
import { yuan } from '@/services/money'
import { CUSTOMER_TYPES, ops, type CustomerTicketType, type MyTicket } from '@/services/ops'
import { assistantName, rules, type RuleGames } from '@/services/rules'
import { openScore } from '@/services/score'
import { scanAndOpen } from '@/services/scanOpen'
import { ses, type MySeat } from '@/services/ses'
import { shop, type Charge } from '@/services/shop'
import { clockOffset, clockText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

/**
 * C-06 游玩中心（S4 spec §4.9）：只显示本人的计时（R31），不显示费用和同桌其他人。
 * 没有结账入口，结账请到前台。S5c 加我的点单和点单入口；S6 加本桌在桌桌游（扫盒子码打开 C-03 再确认登记）。
 * S14c：深色计时头卡、桌游列表、点单、呼叫服务宫格、底部结账提示。
 * S8a 加呼叫服务（呼叫店员、请店员教学、清理；规则讲解从桌游助手发起，有未完成的才在这里显示）：同桌同类只有一条，已有时提示"已在处理"；可撤回待处理的。
 */
// 定稿 C-06：呼叫服务四个小卡片，线性图标 + 名称
const CALL_ICON: Record<(typeof CUSTOMER_TYPES)[number], IconName> = { CALL: 'hand', TEACH: 'book', RULES: 'help', CLEAN: 'brush' }

export default function C06Play() {
  usePageView('C-06')
  const { t } = useT()
  const { session } = useSession()
  const [seat, setSeat] = useState<MySeat | null>()
  const [offset, setOffset] = useState(0)
  const [charges, setCharges] = useState<Charge[]>([])
  const [games, setGames] = useState<MyTableGames>()
  const [calls, setCalls] = useState<MyTicket[]>([])
  const [busy, setBusy] = useState(false)
  const [helper, setHelper] = useState<RuleGames>()

  const load = () =>
    Promise.all([ses.myCurrent(), shop.myCharges(), placement.mine(), ops.myTickets()])
      .then(([s, c, g, tk]) => {
        if (s) setOffset(clockOffset(s.server_time))
        setSeat(s)
        setCharges(c)
        setGames(g)
        setCalls(tk)
      })
      .catch((e) => toast(errorText(e)))

  // 桌游助手单独取：取不到只是不显示入口，不影响计时和呼叫
  const loadHelper = () => rules.games().then(setHelper).catch(() => undefined)

  // 顾客看到的叫法：教学写成"请店员教学"，免得和桌游助手混淆；店员端仍叫"教学"
  const callName = (type: MyTicket['type']) => (type === 'TEACH' ? t('请店员教学') : dictLabel('ops.ticket_type', type))
  const callFor = (type: CustomerTicketType) => calls.find((x) => x.type === type)
  const doCall = async (type: CustomerTicketType) => {
    track.track('service_call_click', { type })
    setBusy(true)
    try {
      const r = await ops.call(type)
      toast(r.existing ? t('已在处理，请稍候') : t('已通知店员'))
      setCalls(await ops.myTickets())
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const withdraw = async (tk: MyTicket) => {
    if (!(await confirm(t('撤回呼叫'), t('撤回“{{name}}”？', { name: callName(tk.type) })))) return
    try {
      await ops.withdraw(tk.id)
      setCalls(await ops.myTickets())
    } catch (e) {
      toast(errorText(e))
    }
  }
  useDidShow(() => {
    if (session) {
      load()
      loadHelper()
    }
  })
  useEffect(() => {
    if (session) {
      load()
      loadHelper()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session])

  /** 有已发布计分表的才显示。这里只知道是哪款桌游，同一款有两个版本在桌上时不猜，从桌游助手里选 */
  const sheetOf = (title: string) => {
    const same = helper?.enabled ? helper.games.filter((x) => x.at_table && x.title_id === title) : []
    return same.length === 1 && same[0].has_sheet ? same[0].edition_id : undefined
  }

  if (!session || seat === undefined) return <View className='page muted'>{t('加载中…')}</View>
  if (!seat)
    return (
      <View className='page'>
        <View className='card center c06__empty'>
          <Icon name='clock' size={40} />
          <Text className='muted'>{t('你当前没有在计时。到店后请店员登记，再扫桌上的二维码绑定。')}</Text>
        </View>
        <View className='btn btn--soft' onClick={() => nav.reLaunch(ROUTES.customer.C01Home)}>
          {t('返回首页')}
        </View>
      </View>
    )
  return (
    <View className='page c06'>
      {/* 定稿 C-06：页头右侧是桌号胶囊；蓝色计时卡 */}
      <Text className='nav-aside nav-aside--tag'>{seat.table_code}</Text>
      <View className='c06__hero'>
        <View className='c06__hero-top'>
          <Text className='c06__label'>{t('我的计时 · {{time}} 开始', { time: clockText(seat.started_at) })}</Text>
          <Text className='c06__table'>{t('计时中')}</Text>
        </View>
        <View className='play-elapsed'>
          <Elapsed startedAt={seat.started_at} offset={offset} withSeconds />
        </View>
        <Text className='c06__since'>{t('从店员登记入桌时开始计时；费用在前台结账时由店员报价')}</Text>
      </View>

      {!!helper?.games.length && (
        <View className='card c06__helper' onClick={() => nav.to(ROUTES.customer.C23Rules)}>
          <View className='c06__helper-icon'>
            <Icon name='book' size={40} />
          </View>
          <View className='c06__game-body'>
            <Text className='c06__game-name'>{assistantName(helper.assistant_name)}</Text>
            <Text className='muted'>{t('规则细则，随时查询')}</Text>
          </View>
          <Icon name='chev' size={28} className='c06__helper-chev' />
        </View>
      )}

      <View className='card'>
        <View className='row'>
          <Text className='card__title'>{t('本桌桌游')}</Text>
          <View className='c06__head-right'>
            {!!games?.games.length && <Text className='c06__count'>{t('{{n}} 盒', { n: games.games.length })}</Text>}
            <Text className='c06__link' onClick={() => nav.to(ROUTES.customer.C18Matches)}>
              {t('记一局 ›')}
            </Text>
          </View>
        </View>
        {!games?.games.length && <Text className='muted'>{t('还没有登记。扫一下盒子上的码就能登记到本桌')}</Text>}
        {games?.games.map((g) => (
          <View key={g.copy_id} className='c06__game' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${g.title_id}`)}>
            <View className='c06__cover'>{g.title_name.slice(0, 1)}</View>
            <View className='c06__game-body'>
              <Text className='c06__game-name'>{g.title_name}</Text>
              <Text className='muted'>
                {g.edition_name} · {t('{{time}} 登记', { time: clockText(g.placed_at) })}
              </Text>
            </View>
            {sheetOf(g.title_id) ? (
              <View
                className='btn btn--soft btn--small c06__score'
                onClick={(e) => {
                  e.stopPropagation()
                  openScore(sheetOf(g.title_id)!)
                }}
              >
                <Icon name='chart' size={30} />
                {t('结算分数')}
              </View>
            ) : (
              <Text className='muted'>›</Text>
            )}
          </View>
        ))}
        <View className='c06__scan' onClick={() => scanAndOpen(false)}>
          <Icon name='scan' size={36} />
          <Text className='c06__scan-text'>{t('扫盒子登记')}</Text>
        </View>
        <View className='muted'>{t('玩完放在桌上即可，店员会归位')}</View>
      </View>

      <View className='card'>
        <View className='row'>
          <Text className='card__title'>{t('我的点单')}</Text>
          <Text className='btn btn--soft btn--small' onClick={() => nav.to(ROUTES.customer.C09Order)}>
            {t('点单')}
          </Text>
        </View>
        {charges.length === 0 && <Text className='muted'>{t('还没有点单')}</Text>}
        {charges.map((c) => (
          <View key={c.id} className='row'>
            <Text>
              {c.name} × {c.qty}
            </Text>
            <Text className='muted'>
              {t('挂到结账')} · <Text className='c06__amount'>{yuan(c.unit_price_fen * c.qty)}</Text>
            </Text>
          </View>
        ))}
        {charges.length > 0 && <Text className='muted'>{t('结账时一起付；要取消请找店员')}</Text>}
      </View>

      <View className='c06__calls'>
          {CUSTOMER_TYPES.filter((type) => type !== 'RULES' || callFor(type)).map((type) => {
            const tk = callFor(type)
            return (
              <View
                key={type}
                className={`c06__call ${tk ? 'c06__call--on' : ''}`}
                onClick={() => (tk ? tk.status === 'OPEN' && withdraw(tk) : !busy && doCall(type))}
              >
                <Icon name={CALL_ICON[type]} size={40} />
                <Text>{callName(type)}</Text>
                {tk && <Text className='c06__call-state'>{dictLabel('ops.ticket_status', tk.status)}</Text>}
              </View>
            )
          })}
      </View>

      <View className='c06__foot'>
        <Icon name='qr' size={36} />
        <Text>{t('结账请到前台，出示会员码即可')}</Text>
      </View>
    </View>
  )
}
