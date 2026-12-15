import { Text, View } from '@tarojs/components'
import type { ReactNode } from 'react'
import { tt, useT } from '@/i18n'
import { minutesText, slotText } from '@/services/reserveTime'
import { EXPERIENCE, PARTY_STATUS, partySize, type Party } from '@/services/rsv'
import './index.scss'

interface Props {
  party: Party
  onClick?: () => void
  /** 卡片下方的操作区（店员取消等） */
  children?: ReactNode
  active?: boolean
}

const STATUS_TONE: Partial<Record<Party['status'], string>> = { OPEN: 'tag--brand', CONFIRMED: 'tag--success' }

/** 拼团卡片（大厅、我的拼团、S-02、S-10 共用；S14c 定稿）：封面、时段、标签、已加入人数点、差几人。 */
export default function PartyCard({ party: p, onClick, children, active }: Props) {
  const { t } = useT()
  const lack = Math.max(0, p.min_size - p.member_count)
  const open = p.status === 'OPEN' || p.status === 'CONFIRMED'
  return (
    <View className={`card party-card ${active ? 'card--on' : ''}`} onClick={onClick}>
      <View className='party-card__main'>
        <View className='party-card__cover party-card__cover--empty'>{p.title ? p.title.name.slice(0, 1) : t('开')}</View>
        <View className='party-card__body'>
          <View className='row'>
            <Text className='party-card__name'>
              {active ? '✓ ' : ''}
              {p.title?.name ?? t('开放局')}
            </Text>
            <Text className={`tag ${STATUS_TONE[p.status] ?? ''}`}>{t(PARTY_STATUS[p.status])}</Text>
          </View>
          <Text className='party-card__time'>
            {slotText(p.start_at, p.end_at)} · {minutesText(p.minutes)}
          </Text>
          <View className='party-card__tags'>
            <Text className='tag'>{t(EXPERIENCE[p.experience])}</Text>
            {p.beginner_friendly && <Text className='tag tag--success'>{t('新手友好')}</Text>}
          </View>
        </View>
      </View>
      {p.intro && <View className='party-card__intro'>“{p.intro}”</View>}
      <View className='party-card__foot'>
        <View className='party-card__seats'>
          {Array.from({ length: p.max_size }, (_, i) => (
            <Text key={i} className={`party-card__seat ${i < p.member_count ? 'party-card__seat--on' : ''}`} />
          ))}
        </View>
        <Text className='muted'>{partySize(p)}</Text>
        {open && <Text className={`party-card__lack ${p.full ? 'muted' : ''}`}>{p.full ? t('已满') : lack > 0 ? t('差 {{n}} 人成团', { n: lack }) : t('还能加入')}</Text>}
      </View>
      <View className='muted party-card__host'>
        {t('发起人：')}{p.organizer_nickname}
        {p.organizer ? t('（我）') : p.joined ? ` · ${t('我已加入')}` : ''}
      </View>
      {p.cancel_reason && p.status === 'CANCELLED' && <View className='muted'>{t('取消原因：')}{tt(p.cancel_reason)}</View>}
      {children}
    </View>
  )
}
