import { Button, Text, View } from '@tarojs/components'
import { useDidShow, useRouter, useShareAppMessage } from '@tarojs/taro'
import { useCallback, useEffect, useState } from 'react'
import { confirm, nav, notify, share, toast, track } from '@/adapters'
import PartyCard from '@/components/PartyCard'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { isoToLocal, slotText } from '@/services/reserveTime'
import { PARTY_ACTIVE, party as api, type Party } from '@/services/rsv'
import { usePageView } from '@/hooks/usePageView'

/**
 * 拼团详情（C-10 子页，S7b spec §4.3、§4.4）：介绍、成员昵称；加入 / 退出 / 取消 / 分享。
 * 分享链接只打开本页，不自动加入。
 */
export default function PartyDetail() {
  usePageView('PartyDetail')
  const { params } = useRouter()
  const id = params.id ?? ''
  const { session } = useSession()
  const [p, setP] = useState<Party>()
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    if (!id) return
    try {
      setP(await api.get(id))
    } catch (e) {
      toast(errorText(e))
    }
  }, [id])
  useEffect(() => {
    if (session) load()
  }, [session, load])
  useDidShow(() => {
    if (session) load()
  })

  const path = `${ROUTES.customer.PartyDetail}?id=${id}`
  useShareAppMessage(() => ({
    title: p ? `${p.title?.name ?? '开放式拼团'} · ${slotText(p.start_at, p.end_at)} · 还差 ${Math.max(0, p.min_size - p.member_count)} 人成团` : '一起来拼团',
    path
  }))

  const run = async (fn: () => Promise<Party>, done: string) => {
    setBusy(true)
    try {
      setP(await fn())
      toast(done)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const join = async () => {
    track.track('party_join_click', { party_id: id })
    await notify.requestSubscribe(['PARTY_CONFIRMED', 'PARTY_CANCELLED']).catch(() => undefined)
    await run(() => api.join(id), '已加入')
  }
  const leave = async () => {
    if (await confirm('退出拼团', '确定退出这个拼团？')) await run(() => api.leave(id), '已退出')
  }
  const cancel = async () => {
    if (await confirm('取消拼团', '取消后所有成员都会收到通知。确定取消？')) await run(() => api.cancel(id), '已取消')
  }
  const doShare = async () => {
    if ((await share.link(path)) === 'copied') toast('链接已复制，发给朋友吧')
  }

  if (!p) {
    return (
      <View className='page'>
        <Text className='muted'>加载中…</Text>
      </View>
    )
  }
  const open = PARTY_ACTIVE(p) && Date.now() < Date.parse(p.deadline_at)
  return (
    <View className='page'>
      <PartyCard party={p} />
      {p.intro && (
        <View className='card'>
          <Text>{p.intro}</Text>
        </View>
      )}
      <View className='card'>
        <Text>成员（{p.member_count}）</Text>
        {(p.members ?? []).map((m, i) => (
          <View key={i} className='muted'>
            {m.nickname}
            {m.organizer ? '（发起人）' : ''}
            {m.me ? '（我）' : ''}
          </View>
        ))}
      </View>
      <Text className='muted'>
        {open ? `截止加入：${isoToLocal(p.deadline_at).day.slice(5)} ${isoToLocal(p.deadline_at).time}` : PARTY_ACTIVE(p) ? '已截止加入' : ''}
      </Text>
      <View className='actions'>
        {open && !p.joined && !p.full && (
          <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={join}>
            加入拼团
          </Button>
        )}
        {open && p.joined && !p.organizer && (
          <Button disabled={busy || undefined} onClick={leave}>
            退出拼团
          </Button>
        )}
        {PARTY_ACTIVE(p) && p.organizer && (
          <Button type='warn' disabled={busy || undefined} onClick={cancel}>
            取消拼团
          </Button>
        )}
        {PARTY_ACTIVE(p) && <Button onClick={doShare}>分享</Button>}
        <Button onClick={() => nav.backOr(ROUTES.customer.C10Party)}>返回</Button>
      </View>
      {p.status === 'CONFIRMED' && <Text className='muted'>已成团！到店后告诉店员你的拼团，店员会为你们安排桌位。</Text>}
    </View>
  )
}
