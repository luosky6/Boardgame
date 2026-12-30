import { dictLabel } from '@boardgame/labels'
import { Button, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useRef, useState } from 'react'
import { confirm, nav, scan, toast, track } from '@/adapters'
import { useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { ApiError, errorText } from '@/services/api'
import { slotText } from '@/services/reserveTime'
import { rsv, type Party, type Reservation } from '@/services/rsv'
import { ses, type BoardTable, type RegisterBody, type Session } from '@/services/ses'
import { registrationInfo } from '@/services/staffMap'
import PendingNote from '@/components/PendingNote'
import { pendingOf, registerOp } from '@/services/pending'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

/** 一次登记最多人数，与后端 RegisterIn 上限一致（≥ 预约、拼团人数配置的上限，关联时不会截断） */
const MAX = 100

/**
 * S-02 入桌登记（S4 spec §4.2）：选人数，可选扫会员码（只记录，提交时一起绑定），确认后计时开始。
 * 空桌登记即锁桌；人数超过建议容量只提示不拒绝。
 * S7a：可关联今天待到店的预约（人数自动带入）；登记到被别的预约预留的桌要二次确认。
 * S7b：也可关联今天已成团的拼团（人数带入成员数）；预约和拼团只能选一个。
 */
export default function S02Register() {
  usePageView('S-02')
  const { t } = useT()
  const { params } = useRouter()
  const tableId = params.table_id ?? ''
  const { session, can } = useSession({ staff: true })
  const [table, setTable] = useState<BoardTable>()
  const [loadError, setLoadError] = useState('')
  const latestLoad = useRef(0)
  const [chosenCount, setCount] = useState<number>()
  const count = chosenCount ?? (table?.session_id ? 1 : Math.max(1, Math.min(table?.capacity ?? 1, 4)))
  const [codes, setCodes] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [arrivals, setArrivals] = useState<Reservation[]>([])
  const [parties, setParties] = useState<Party[]>([])
  const [linked, setLinked] = useState<Reservation>()
  const [linkedParty, setLinkedParty] = useState<Party>()

  // 人数以实时桌况为准。追加默认一人，店员手动选过或关联预约后保留选择。
  const loadTable = async () => {
    const request = ++latestLoad.current
    setTable(undefined)
    setLoadError('')
    try {
      const current = (await ses.board()).tables.find((x) => x.table_id === tableId)
      if (request !== latestLoad.current) return
      if (!current) return setLoadError(t('未找到该桌位'))
      setTable(current)
      nav.setTitle(`${t('入桌登记')} · ${current.code}`)
    } catch (e) {
      if (request === latestLoad.current) setLoadError(errorText(e))
    }
  }
  useDidShow(() => { void loadTable() })

  // 没有 ses.seat.add 时接口 403，按没有预约处理
  useDidShow(() => {
    rsv
      .arrivals()
      .then((a) => (setArrivals(a.reservations), setParties(a.parties)))
      .catch(() => (setArrivals([]), setParties([])))
  })

  const link = (r: Reservation) => {
    setLinkedParty(undefined)
    if (linked?.id === r.id) return setLinked(undefined)
    setLinked(r)
    setCount(Math.min(MAX, r.party_size))
  }

  const linkParty = (p: Party) => {
    setLinked(undefined)
    if (linkedParty?.id === p.id) return setLinkedParty(undefined)
    setLinkedParty(p)
    setCount(Math.min(MAX, p.member_count))
  }

  const scanCode = async () => {
    if (codes.length >= count) return toast(t('会员码数量不能超过人数'))
    const res = await scan.scan()
    if (!res) return
    if (codes.includes(res.value)) return toast(t('这张会员码已扫过'))
    setCodes([...codes, res.value])
  }

  // 上一次登记没收到结果时，先确认再登记下一批（S37）
  const op = registerOp(tableId)
  const store = session ? pendingOf(session.user.id) : undefined
  const unsure = store?.unsure<RegisterBody>(op)
  const send = (body: RegisterBody, key: string) => ses.register(tableId, body, key)

  const done = (out: Session, n: number) => {
    toast(out.over_capacity ? t('已登记，超过建议人数 {{n}}', { n: out.capacity }) : t('已登记 {{count}} 位', { count: n }))
    nav.redirect(`${ROUTES.staff.S03Session}?id=${out.id}`)
  }
  const failed = (e: unknown) => toast(store?.get(op) ? t('没有收到结果，请先确认') : errorText(e))

  const retry = async () => {
    if (!store || !unsure || busy || store.busy(op)) return
    setBusy(true)
    try {
      done(await store.retry<RegisterBody, Session>(op, send), unsure.body.count)
    } catch (e) {
      failed(e)
    } finally {
      setBusy(false)
    }
  }

  const drop = async () => {
    if (!store || !unsure || busy || store.busy(op)) return
    setBusy(true) // 对话框关掉之前不能点“确认结果”
    try {
      const current = (await ses.board()).tables.find((x) => x.table_id === tableId)
      if (!current) return toast(t('未找到该桌位'))
      const n = current.seats.length
      const content = t('这桌现在有 {{n}} 位玩家在计时。确定后清除提示，不再登记这 {{count}} 位。', { n, count: unsure.body.count })
      if (!(await confirm(t('不再提交'), content))) return
      store.drop(op)
      setTable(current)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const submit = async (confirmHeld = false) => {
    if (!store || !table || !registrationInfo(table, count, can).allowed) return
    if (codes.length > count) return toast(t('会员码数量不能超过人数'))
    if (store.busy(op)) return toast(t('正在登记，请稍候'))
    setBusy(true)
    try {
      track.track('staff_action', { action: 'register', players: count, bound: codes.length })
      const body: RegisterBody = {
        count,
        identity_codes: codes,
        reservation_id: linked?.id ?? null,
        party_id: linkedParty?.id ?? null,
        confirm_held: confirmHeld
      }
      done(await store.submit<RegisterBody, Session>(op, body, send), count)
    } catch (e) {
      if (e instanceof ApiError && e.code === 'SES_TABLE_HELD') {
        setBusy(false)
        if (await confirm(t('此桌已预定'), errorText(e))) return await submit(true)
        return
      }
      failed(e)
    } finally {
      setBusy(false)
    }
  }

  if (unsure) {
    return (
      <View className='page'>
        <PendingNote text={t('登记 {{count}} 位', { count: unsure.body.count })} at={unsure.at} busy={busy} onRetry={retry} onDrop={drop} />
      </View>
    )
  }

  if (!table && loadError) {
    return (
      <View className='page'>
        <Text className='error'>{loadError}</Text>
        <Button onClick={loadTable}>{t('重试')}</Button>
      </View>
    )
  }
  if (!table || !session) return <View className='page muted'>{t('加载中…')}</View>
  const { capacity } = table
  const { status, existing, over, allowed } = registrationInfo(table, count, can)
  if (!allowed) return <View className='page muted'>{status === 'OFF' ? t('该桌停用中') : t('没有入桌登记权限')}</View>

  return (
    <View className='page page--with-bar s02'>
      <View className='head'>
        <Text className='head__sub'>
          {capacity > 0 ? `${t('{{count}} 人桌', { count: capacity })} · ` : ''}
          {status === 'BUSY' ? t('在桌 {{existing}} 人，新增 {{count}} 人', { existing, count }) : t('登记即锁桌')}
        </Text>
        <Text className={`tag tag--${status === 'BUSY' ? 'brand' : status === 'HELD' ? 'warning' : 'success'}`}>
          {dictLabel('str.floor_status', status)}
        </Text>
      </View>
      <View className='list'>
        <View className='list__row'>
          <View className='list__main'>
            <Text className='list__title'>{status === 'BUSY' ? t('新增人数') : t('人数')}</Text>
            <Text className={over ? 'error' : 'muted'}>
              {over
                ? t('超过建议人数 {{n}}，仍可登记', { n: capacity })
                : capacity > 0
                  ? t('超过 {{n}} 人只提示，不拒绝', { n: capacity })
                  : t('超过建议人数只提示，不拒绝')}
            </Text>
          </View>
          <View className='stepper'>
            <Text className='stepper__btn' onClick={() => setCount(Math.max(1, count - 1))}>
              −
            </Text>
            <Text className='stepper__value'>{count}</Text>
            <Text className='stepper__btn stepper__btn--plus' onClick={() => setCount(Math.min(MAX, count + 1))}>
              +
            </Text>
          </View>
        </View>
      </View>
      {arrivals.length > 0 && (
        <>
          <View className='group'>
            <Text>{t('关联今天的预约（可选）')}</Text>
          </View>
          <View className='list'>
            {arrivals.map((r) => {
              const on = linked?.id === r.id
              return (
                <View key={r.id} className='list__row' onClick={() => link(r)}>
                  <Text className={`check ${on ? 'check--on' : ''}`}>{on ? '✓' : ''}</Text>
                  <View className='list__main'>
                    <Text className='list__title'>
                      {slotText(r.start_at, r.end_at)} · {t('{{count}} 人', { count: r.party_size })}
                    </Text>
                    <Text className='muted'>
                      {r.user_id ? r.user_nickname || r.user_code : r.note || t('电话预定')}
                      {r.held_table_code ? ` · ${t('预留 {{code}}', { code: r.held_table_code })}` : ''}
                      {r.wish_titles.length > 0 ? ` · ${t('想玩 {{names}}', { names: r.wish_titles.map((w) => w.name).join(t('、')) })}` : ''}
                    </Text>
                  </View>
                  {on && <Text className='tag tag--brand'>{t('人数已带入')}</Text>}
                </View>
              )
            })}
          </View>
        </>
      )}
      {parties.length > 0 && (
        <>
          <View className='group'>
            <Text>{t('关联今天已成团的拼团（可选）')}</Text>
            {arrivals.length > 0 && <Text className='muted'>{t('和预约只能选一个')}</Text>}
          </View>
          <View className='list'>
            {parties.map((p) => {
              const on = linkedParty?.id === p.id
              return (
                <View key={p.id} className='list__row' onClick={() => linkParty(p)}>
                  <Text className={`check ${on ? 'check--on' : ''}`}>{on ? '✓' : ''}</Text>
                  <View className='list__main'>
                    <Text className='list__title'>
                      {slotText(p.start_at, p.end_at)} {p.title?.name ?? t('拼团')}
                    </Text>
                    <Text className='muted'>{t('{{count}} 人成团', { count: p.member_count })}</Text>
                  </View>
                  {on && <Text className='tag tag--brand'>{t('人数已带入')}</Text>}
                </View>
              )
            })}
          </View>
        </>
      )}
      <View className='list'>
        <View className='list__row'>
          <View className='list__main'>
            <Text className='list__title'>{t('会员码（可选） · 已扫 {{n}} 张', { n: codes.length })}</Text>
            {codes.length > 0 && (
              <Text className='muted' onClick={() => setCodes([])}>
                {t('清空')}
              </Text>
            )}
          </View>
          {can('ses.seat.bind') && (
            <Text className='btn btn--soft btn--small' onClick={scanCode}>
              {t('扫会员码')}
            </Text>
          )}
        </View>
      </View>
      <View className='note'>
        {t('确认后新增玩家开始计时。请在本桌玩家列表查看实际访客编号，之后仍可扫码绑定。')}
      </View>
      <View className='bottom-bar'>
        <View className='list__main'>
          <Text className='muted'>
            {t('新增 {{count}} 人', { count })}
          </Text>
          <Text className={codes.length > count ? 'error' : 'muted'}>
            {codes.length > count ? t('会员码数量不能超过人数') : t('待绑定 {{n}} 人', { n: codes.length })}
          </Text>
        </View>
        <Button type='primary' loading={busy || undefined} disabled={(busy || codes.length > count) || undefined} onClick={() => submit()}>
          {t('确认登记，开始计时')}
        </Button>
      </View>
    </View>
  )
}
