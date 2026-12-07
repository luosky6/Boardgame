import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import Icon from '@/components/Icon'
import Cover from '@/components/Cover'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { ROUTES, STAFF_TABS } from '@/routes'
import { call, errorText } from '@/services/api'
import { COPY_STATUS, placement, query, type CopyOut, type CopyStatus } from '@/services/games'
import { scanAndOpen } from '@/services/scanOpen'
import { usePageView } from '@/hooks/usePageView'

const TABS: CopyStatus[] = ['ON_SHELF', 'ON_TABLE', 'TO_RESHELVE', 'INSPECTION', 'MAINTENANCE']
const PAGE = 100

/**
 * S-05 桌游：按状态分页签的库存列表、搜索（编号或作品名）、扫盒子码打开 S-06。
 * S6：在桌、待归位页签；待归位数量即店员待办；可多选批量归位。
 * 选择模式 `?pick=<桌 id>&code=<桌号>`（从 S-03"登记桌游"进来）：点一盒即登记到该桌。
 */
export default function S05Games() {
  usePageView('S-05')
  const { params } = useRouter()
  const pick = params.pick ? { id: params.pick, code: params.code ?? '' } : undefined
  const { can } = useSession({ staff: true })
  const [status, setStatus] = useState<CopyStatus>('ON_SHELF')
  const [q, setQ] = useState('')
  const [items, setItems] = useState<CopyOut[]>([])
  const [more, setMore] = useState(false)
  const [todo, setTodo] = useState(0)
  const [chosen, setChosen] = useState<string[]>([])

  const load = useCallback(
    async (s: CopyStatus, append?: string) => {
      try {
        const page = await call<CopyOut[]>('/api/v1/gam/copies' + query({ status: s, q: q.trim() || undefined, after_code: append, limit: PAGE }))
        setItems((prev) => (append ? [...prev, ...page] : page))
        setMore(page.length === PAGE)
        if (!append) setChosen([])
        // 没有 gam.reshelve 时接口 403，按 0 处理
        setTodo((await placement.toReshelveCount().catch(() => ({ count: 0 }))).count)
      } catch (e) {
        toast(errorText(e))
      }
    },
    [q]
  )
  useDidShow(() => {
    load(status)
  })

  const switchTo = (s: CopyStatus) => {
    setStatus(s)
    load(s)
  }

  const reshelvable = status === 'ON_TABLE' || status === 'TO_RESHELVE'
  const toggle = (id: string) => setChosen((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]))

  const reshelve = async () => {
    if (!chosen.length || !(await confirm('归位', `这 ${chosen.length} 盒已放回货架？`))) return
    try {
      const out = await placement.reshelve(chosen)
      toast(`已归位 ${out.reshelved} 盒`)
      load(status)
    } catch (e) {
      toast(errorText(e))
    }
  }

  const placeTo = async (c: CopyOut) => {
    if (!pick) return
    try {
      const out = await placement.place(c.id, { table_id: pick.id })
      toast(out.warnings[0] ?? `已登记到 ${pick.code}`)
      nav.backOr(ROUTES.staff.S01Tables)
    } catch (e) {
      toast(errorText(e))
    }
  }

  const tap = (c: CopyOut) => {
    if (pick) return placeTo(c)
    if (reshelvable && can('gam.reshelve')) return toggle(c.id)
    nav.to(`${ROUTES.staff.S06Copy}?id=${c.id}`)
  }

  const tabs = pick ? (['ON_SHELF', 'TO_RESHELVE', 'ON_TABLE'] as CopyStatus[]) : TABS
  const picking = !pick && reshelvable && can('gam.reshelve')
  return (
    <View className='page'>
      <View className='head' style={{ marginBottom: '12px' }}>
        <Text className='page__title'>{pick ? `登记到 ${pick.code}` : '桌游'}</Text>
        {!pick && (
          <View className='icon-btn' onClick={() => scanAndOpen(true)}>
            <Icon name='scan' size={18} />
          </View>
        )}
      </View>
      <View className='search'>
        <Icon name='search' size={16} />
        <Input className='search__input' placeholder='编号或作品名' confirmType='search' value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={() => load(status)} />
        {q && (
          <Text className='muted' onClick={() => load(status)}>
            搜索
          </Text>
        )}
      </View>
      <View className='chips chips--scroll'>
        {tabs.map((s) => (
          <Text key={s} className={`chip ${status === s ? 'chip--on' : ''}`} onClick={() => switchTo(s)}>
            {COPY_STATUS[s]}
            {s === 'TO_RESHELVE' && todo > 0 ? ` ${todo}` : ''}
          </Text>
        ))}
      </View>
      {!pick && todo > 0 && status !== 'TO_RESHELVE' && (
        <View className='note note--warn' style={{ marginTop: '12px' }} onClick={() => switchTo('TO_RESHELVE')}>
          <Text>待办：{todo} 盒桌游待归位 ›</Text>
        </View>
      )}
      {picking && items.length > 0 && (
        <View className='note note--warn' style={{ marginTop: '12px' }}>
          <Text>点选后可批量归位；看单盒详情请扫盒子码或点名称。</Text>
        </View>
      )}
      <View className='list' style={{ marginTop: '12px' }}>
        {items.length === 0 && (
          <View className='list__row'>
            <Text className='muted'>没有{COPY_STATUS[status]}的库存</Text>
          </View>
        )}
        {items.map((c) => {
          const on = chosen.includes(c.id)
          return (
            <View key={c.id} className='list__row game-copy' onClick={() => tap(c)}>
              {picking && <Text className={`check ${on ? 'check--on' : ''}`}>{on ? '✓' : ''}</Text>}
              <Cover name={c.title_name} url={c.title_cover_url} />
              <View
                className='list__main'
                onClick={(e) => {
                  if (!picking) return
                  e.stopPropagation()
                  nav.to(`${ROUTES.staff.S06Copy}?id=${c.id}`)
                }}
              >
                <Text className='list__title'>
                  {c.title_name} <Text className='muted'>{c.code}</Text>
                </Text>
                <Text className='muted'>
                  {c.table_code ? `${c.status === 'ON_TABLE' ? '在' : '原在'} ${c.table_code} · ` : ''}
                  {c.home_shelf_code ? `归 ${c.home_shelf_code}` : '无归属层'} · {c.edition_name}
                </Text>
              </View>
            </View>
          )
        })}
      </View>
      {more && (
        <Text className='btn btn--ghost btn--small' onClick={() => load(status, items[items.length - 1]?.code)}>
          加载更多
        </Text>
      )}
      {picking && chosen.length > 0 && (
        <View className='dock'>
          <Text>已选 {chosen.length} 盒</Text>
          <Button size='mini' type='primary' onClick={reshelve}>
            归位（{chosen.length}）
          </Button>
        </View>
      )}
      {pick ? (
        <Text className='btn btn--ghost' onClick={() => nav.backOr(ROUTES.staff.S01Tables)}>
          取消
        </Text>
      ) : (
        <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S05Games} />
      )}
    </View>
  )
}
