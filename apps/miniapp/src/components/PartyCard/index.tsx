import { Text, View } from '@tarojs/components'
import type { ReactNode } from 'react'
import { minutesText, slotText } from '@/services/reserveTime'
import { EXPERIENCE, PARTY_STATUS, partySize, type Party } from '@/services/rsv'

interface Props {
  party: Party
  onClick?: () => void
  /** 卡片下方的操作区（店员取消等） */
  children?: ReactNode
  active?: boolean
}

/** 拼团卡片（大厅、我的拼团、S-02、S-10 共用）。 */
export default function PartyCard({ party: p, onClick, children, active }: Props) {
  return (
    <View className={`card ${active ? 'card--on' : ''}`} onClick={onClick}>
      <View className='row'>
        <Text>
          {active ? '✓ ' : ''}
          {p.title?.name ?? '开放式'} · {slotText(p.start_at, p.end_at)}
        </Text>
        <Text className={p.status === 'CONFIRMED' ? '' : 'muted'}>{PARTY_STATUS[p.status]}</Text>
      </View>
      <View className='muted'>
        {partySize(p)} · {minutesText(p.minutes)} · {EXPERIENCE[p.experience]}
        {p.beginner_friendly ? ' · 新手友好' : ''}
      </View>
      <View className='muted'>
        发起人：{p.organizer_nickname}
        {p.organizer ? '（我）' : p.joined ? ' · 我已加入' : ''}
      </View>
      {p.cancel_reason && p.status === 'CANCELLED' && <View className='muted'>取消原因：{p.cancel_reason}</View>}
      {children}
    </View>
  )
}
