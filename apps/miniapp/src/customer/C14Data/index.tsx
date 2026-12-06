import { Button, Image, Text, View } from '@tarojs/components'
import { useDidShow, useRouter, useShareAppMessage } from '@tarojs/taro'
import { useState } from 'react'
import { nav, share, toast, track } from '@/adapters'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { SLOT_TEXT, WEEKDAY, dat, hoursText, periodText, type PersonalStats, type Report, type ReportBrief } from '@/services/dat'
import { usePageView } from '@/hooks/usePageView'

/**
 * C-14 个人数据（S9b spec §6）：不带参数为实时统计 + 报告列表；`?period=` 为某一期报告和分享卡片。
 * 只显示本人的数据；同伴只显示开启了同伴可见的人，分享卡片不含同伴。
 */
export default function C14Data() {
  usePageView('C-14')
  const { params } = useRouter()
  return params.period ? <ReportView period={params.period} /> : <MyData />
}

function MyData() {
  const [stats, setStats] = useState<PersonalStats>()
  const [reports, setReports] = useState<ReportBrief[]>([])
  const [error, setError] = useState('')
  useDidShow(() => {
    Promise.all([dat.myStats(), dat.myReports()])
      .then(([s, r]) => (setStats(s), setReports(r), setError('')))
      .catch((e) => setError(errorText(e)))
  })

  if (error) return <View className='page card center error'>{error}</View>
  if (!stats) return <View className='page muted'>加载中…</View>
  return (
    <View className='page'>
      {stats.visits === 0 ? <View className='card center muted'>还没有游玩记录</View> : <StatsBlocks stats={stats} trend />}
      <View className='card'>
        <View className='card__title'>
          <Text>月度 / 年度报告</Text>
        </View>
        {reports.length === 0 && <Text className='muted'>每个月结束后会生成上个月的报告</Text>}
        {reports.map((r) => (
          <View key={r.period} className='row' onClick={() => nav.to(`${ROUTES.customer.C14Data}?period=${r.period}`)}>
            <Text>
              {periodText(r.period)}
              {r.kind === 'YEAR' ? '年度报告' : '报告'}
            </Text>
            <Text className='muted'>查看 ›</Text>
          </View>
        ))}
      </View>
    </View>
  )
}

function StatsBlocks({ stats, trend }: { stats: PersonalStats; trend: boolean }) {
  const maxMin = Math.max(1, ...stats.months.map((m) => m.minutes))
  return (
    <>
      <View className='card'>
        <View className='card__title'>
          <Text>时长与到店</Text>
        </View>
        <View className='row'>
          <Text>累计游玩</Text>
          <Text>{hoursText(stats.total_minutes)}</Text>
        </View>
        <View className='row'>
          <Text>到店</Text>
          <Text>
            {stats.visits} 次 · {stats.visit_days} 天
          </Text>
        </View>
        {stats.first_visit && (
          <View className='row'>
            <Text>首次到店</Text>
            <Text>{stats.first_visit}</Text>
          </View>
        )}
        {stats.top_slot && (
          <View className='row'>
            <Text>最常来</Text>
            <Text>
              {WEEKDAY[stats.top_slot.weekday]}
              {SLOT_TEXT[stats.top_slot.slot]}
            </Text>
          </View>
        )}
        {stats.playing_now && <Text className='muted'>正在计时的这次算到现在</Text>}
        {stats.months.length > 0 && (
          <View>
            <Text className='muted'>{trend ? '近 12 个月' : '每月'}游玩时长</Text>
            <View style={{ display: 'flex', alignItems: 'flex-end', height: '80px', gap: '4px', marginTop: '8px' }}>
              {stats.months.map((m) => (
                <View
                  key={m.month}
                  style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'flex-end', height: '100%' }}
                >
                  <View
                    style={{
                      width: '100%',
                      height: `${Math.round((m.minutes / maxMin) * 64)}px`,
                      minHeight: m.minutes > 0 ? '2px' : '0',
                      background: '#2a6fdb',
                      borderRadius: '4px 4px 0 0'
                    }}
                  />
                  <Text className='muted' style={{ fontSize: '10px' }}>
                    {Number(m.month.slice(5))}
                  </Text>
                </View>
              ))}
            </View>
          </View>
        )}
      </View>

      <View className='card'>
        <View className='card__title'>
          <Text>桌游与偏好</Text>
        </View>
        {stats.titles.length === 0 && <Text className='muted'>还没有在桌记录</Text>}
        {stats.titles.slice(0, 10).map((t) => (
          <View key={t.title_id} className='row' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${t.title_id}`)}>
            <Text>{t.name}</Text>
            <Text className='muted'>
              {t.times} 次 · 最近 {t.last_day}
            </Text>
          </View>
        ))}
        {stats.mechanics.length > 0 && (
          <View className='row'>
            <Text>偏好机制</Text>
            <Text>{stats.mechanics.map((m) => m.name).join('、')}</Text>
          </View>
        )}
        {stats.avg_difficulty !== null && stats.avg_difficulty !== undefined && (
          <View className='row'>
            <Text>平均难度</Text>
            <Text>{stats.avg_difficulty} / 5</Text>
          </View>
        )}
        {stats.titles.length > 0 && <Text className='muted'>根据你在桌的桌游推断，仅供参考</Text>}
      </View>

      <View className='card'>
        <View className='card__title'>
          <Text>常一起玩的人</Text>
        </View>
        {stats.companions.length === 0 && <Text className='muted'>暂无</Text>}
        {stats.companions.map((c, i) => (
          <View key={i} className='row'>
            <View style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              {c.avatar_url && <Image src={c.avatar_url} style={{ width: '24px', height: '24px', borderRadius: '12px' }} />}
              <Text>{c.nickname}</Text>
            </View>
            <Text className='muted'>同桌 {c.times} 次</Text>
          </View>
        ))}
        <View className='muted' onClick={() => nav.to(ROUTES.customer.C11Me)}>
          <Text>只显示开启了同伴可见的玩家 · 设置我的可见性 ›</Text>
        </View>
      </View>
    </>
  )
}

function ReportView({ period }: { period: string }) {
  const [rep, setRep] = useState<Report>()
  const [error, setError] = useState('')
  useDidShow(() => {
    dat
      .myReport(period)
      .then((r) => (setRep(r), setError('')))
      .catch((e) => setError(errorText(e)))
  })
  const path = `${ROUTES.customer.C14Data}?period=${period}`
  useShareAppMessage(() => ({ title: `我的${periodText(period)}桌游报告`, path }))

  if (error) return <View className='page card center error'>{error}</View>
  if (!rep) return <View className='page muted'>加载中…</View>
  const s = rep.stats
  const doShare = async () => {
    track.track('report_share', { period })
    if ((await share.link(path)) === 'copied') toast('链接已复制，发给朋友吧')
  }
  return (
    <View className='page'>
      {/* 分享卡片：只含本人的时长、次数、最常玩的作品、偏好机制；不含同伴 */}
      <View className='card center' style={{ background: '#f2f6fd' }}>
        <View className='page__title'>
          <Text>
            {periodText(period)}
            {rep.kind === 'YEAR' ? '年度' : ''}桌游报告
          </Text>
        </View>
        <View>
          <Text>
            玩了 {hoursText(s.total_minutes)} · 到店 {s.visits} 次
          </Text>
        </View>
        {s.titles[0] && (
          <View>
            <Text>最常玩：{s.titles[0].name}</Text>
          </View>
        )}
        {s.mechanics.length > 0 && (
          <View>
            <Text className='muted'>偏好：{s.mechanics.map((m) => m.name).join('、')}</Text>
          </View>
        )}
      </View>
      <Button type='primary' onClick={doShare}>
        分享报告
      </Button>
      {s.visits === 0 ? <View className='card center muted'>这一期没有游玩记录</View> : <StatsBlocks stats={s} trend={false} />}
    </View>
  )
}
