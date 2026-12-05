import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { nav, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { ROUTES, STAFF_TABS } from '@/routes'
import { call, errorText } from '@/services/api'
import { COPY_STATUS, query, type CopyOut, type CopyStatus } from '@/services/games'
import { scanAndOpen } from '@/services/scanOpen'

const TABS: CopyStatus[] = ['ON_SHELF', 'INSPECTION', 'MAINTENANCE']
const PAGE = 100

/**
 * S-05 桌游（S3 部分）：按状态分页签的库存列表、搜索（编号或作品名）、扫盒子码打开 S-06。
 * "在桌""待归位"页签在 S6 借还加入。
 */
export default function S05Games() {
  useSession({ staff: true })
  const [status, setStatus] = useState<CopyStatus>('ON_SHELF')
  const [q, setQ] = useState('')
  const [items, setItems] = useState<CopyOut[]>([])
  const [more, setMore] = useState(false)

  const load = useCallback(
    async (s: CopyStatus, append?: string) => {
      try {
        const page = await call<CopyOut[]>('/api/v1/gam/copies' + query({ status: s, q: q.trim() || undefined, after_code: append, limit: PAGE }))
        setItems((prev) => (append ? [...prev, ...page] : page))
        setMore(page.length === PAGE)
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

  return (
    <View className='page'>
      <View className='row'>
        <Text className='page__title'>桌游</Text>
        <Button size='mini' onClick={() => scanAndOpen(true)}>
          扫一扫
        </Button>
      </View>
      <View className='chips'>
        {TABS.map((s) => (
          <Text key={s} className={`chip ${status === s ? 'chip--on' : ''}`} onClick={() => switchTo(s)}>
            {COPY_STATUS[s]}
          </Text>
        ))}
      </View>
      <View className='row'>
        <Input className='field' style={{ flex: 1 }} placeholder='编号或作品名' confirmType='search' value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={() => load(status)} />
        <Button size='mini' onClick={() => load(status)}>
          搜索
        </Button>
      </View>
      {items.length === 0 && (
        <View className='card center muted'>
          <Text>没有{COPY_STATUS[status]}的库存</Text>
        </View>
      )}
      {items.map((c) => (
        <View key={c.id} className='card' onClick={() => nav.to(`${ROUTES.staff.S06Copy}?id=${c.id}`)}>
          <View className='row'>
            <Text>{c.title_name}</Text>
            <Text className='muted'>{c.home_shelf_code ?? '未归位'}</Text>
          </View>
          <View className='muted'>
            <Text>
              {c.code} · {c.edition_name}
            </Text>
          </View>
        </View>
      ))}
      {more && (
        <Button size='mini' onClick={() => load(status, items[items.length - 1]?.code)}>
          加载更多
        </Button>
      )}
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S05Games} />
    </View>
  )
}
