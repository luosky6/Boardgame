import { dictLabel } from '@boardgame/labels'
import { Button, Image, Text, View } from '@tarojs/components'
import { useDidShow, useRouter, useShareAppMessage } from '@tarojs/taro'
import { useState } from 'react'
import { nav, share, toast, track } from '@/adapters'
import { tt, useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { WEEKDAY, dat, hoursText, periodText, type PersonalStats, type Report, type ReportBrief } from '@/services/dat'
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
  const { t, lang } = useT()
  const [stats, setStats] = useState<PersonalStats>()
  const [reports, setReports] = useState<ReportBrief[]>([])
  const [error, setError] = useState('')
  useDidShow(() => {
    Promise.all([dat.myStats(), dat.myReports()])
      .then(([s, r]) => (setStats(s), setReports(r), setError('')))
      .catch((e) => setError(errorText(e)))
  })

  if (error) return <View className='page card center error'>{error}</View>
  if (!stats) return <View className='page muted'>{t('加载中…')}</View>
  return (
    <View className='page'>
      {stats.visits === 0 ? <View className='card center muted'>{t('还没有游玩记录')}</View> : <StatsBlocks stats={stats} trend />}
      <View className='card'>
        <View className='card__title'>
          <Text>{t('月度 / 年度报告')}</Text>
        </View>
        {reports.length === 0 && <Text className='muted'>{t('每个月结束后会生成上个月的报告')}</Text>}
        {reports.map((r) => (
          <View key={r.period} className='row' onClick={() => nav.to(`${ROUTES.customer.C14Data}?period=${r.period}`)}>
            <Text>
              {periodText(r.period)}
              {lang === 'en' ? ' ' : ''}
              {r.kind === 'YEAR' ? t('年度报告') : t('报告')}
            </Text>
            <Text className='muted'>{t('查看 ›')}</Text>
          </View>
        ))}
      </View>
    </View>
  )
}

function StatsBlocks({ stats, trend }: { stats: PersonalStats; trend: boolean }) {
  const { t, lang } = useT()
  const maxMin = Math.max(1, ...stats.months.map((m) => m.minutes))
  return (
    <>
      <View className='card'>
        <View className='card__title'>
          <Text>{t('时长与到店')}</Text>
        </View>
        <View className='row'>
          <Text>{t('累计游玩')}</Text>
          <Text>{hoursText(stats.total_minutes)}</Text>
        </View>
        <View className='row'>
          <Text>{t('到店')}</Text>
          <Text>{t('{{n}} 次', { n: stats.visits }) + ' · ' + t('{{days}} 天', { days: stats.visit_days })}</Text>
        </View>
        {stats.first_visit && (
          <View className='row'>
            <Text>{t('首次到店')}</Text>
            <Text>{stats.first_visit}</Text>
          </View>
        )}
        {stats.top_slot && (
          <View className='row'>
            <Text>{t('最常来')}</Text>
            <Text>
              {t(WEEKDAY[stats.top_slot.weekday])}
              {lang === 'en' ? ' ' : ''}
              {dictLabel('dat.play_slot', stats.top_slot.slot)}
            </Text>
          </View>
        )}
        {stats.playing_now && <Text className='muted'>{t('正在计时的这次算到现在')}</Text>}
        {stats.months.length > 0 && (
          <View>
            <Text className='muted'>{trend ? t('近 12 个月游玩时长') : t('每月游玩时长')}</Text>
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
          <Text>{t('桌游与偏好')}</Text>
        </View>
        {stats.titles.length === 0 && <Text className='muted'>{t('还没有在桌记录')}</Text>}
        {stats.titles.slice(0, 10).map((it) => (
          <View key={it.title_id} className='row' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${it.title_id}`)}>
            <Text>{tt(it.name)}</Text>
            <Text className='muted'>
              {t('{{n}} 次 · 最近 {{day}}', { n: it.times, day: it.last_day })}
            </Text>
          </View>
        ))}
        {stats.mechanics.length > 0 && (
          <View className='row'>
            <Text>{t('偏好机制')}</Text>
            <Text>{stats.mechanics.map((m) => m.name).join(t('、'))}</Text>
          </View>
        )}
        {stats.avg_difficulty !== null && stats.avg_difficulty !== undefined && (
          <View className='row'>
            <Text>{t('平均难度')}</Text>
            <Text>{stats.avg_difficulty} / 5</Text>
          </View>
        )}
        {stats.titles.length > 0 && <Text className='muted'>{t('根据你在桌的桌游推断，仅供参考')}</Text>}
      </View>

      <View className='card'>
        <View className='card__title'>
          <Text>{t('常一起玩的人')}</Text>
        </View>
        {stats.companions.length === 0 && <Text className='muted'>{t('暂无')}</Text>}
        {stats.companions.map((c, i) => (
          <View key={i} className='row'>
            <View style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              {c.avatar_url && <Image src={c.avatar_url} style={{ width: '24px', height: '24px', borderRadius: '12px' }} />}
              <Text>{c.nickname}</Text>
            </View>
            <Text className='muted'>{t('同桌 {{n}} 次', { n: c.times })}</Text>
          </View>
        ))}
        <View className='muted' onClick={() => nav.to(ROUTES.customer.C11Me)}>
          <Text>{t('只显示开启了同伴可见的玩家 · 设置我的可见性 ›')}</Text>
        </View>
      </View>
    </>
  )
}

function ReportView({ period }: { period: string }) {
  const { t } = useT()
  const [rep, setRep] = useState<Report>()
  const [error, setError] = useState('')
  useDidShow(() => {
    dat
      .myReport(period)
      .then((r) => (setRep(r), setError('')))
      .catch((e) => setError(errorText(e)))
  })
  const path = `${ROUTES.customer.C14Data}?period=${period}`
  useShareAppMessage(() => ({ title: t('我的{{period}}桌游报告', { period: periodText(period) }), path }))

  if (error) return <View className='page card center error'>{error}</View>
  if (!rep) return <View className='page muted'>{t('加载中…')}</View>
  const s = rep.stats
  const doShare = async () => {
    track.track('report_share', { period })
    if ((await share.link(path)) === 'copied') toast(t('链接已复制，发给朋友吧'))
  }
  return (
    <View className='page'>
      {/* 分享卡片：只含本人的时长、次数、最常玩的作品、偏好机制；不含同伴 */}
      <View className='card center' style={{ background: '#f2f6fd' }}>
        <View className='page__title'>
          <Text>
            {rep.kind === 'YEAR' ? t('{{period}}年度桌游报告', { period: periodText(period) }) : t('{{period}}桌游报告', { period: periodText(period) })}
          </Text>
        </View>
        <View>
          <Text>
            {t('玩了 {{hours}} · 到店 {{n}} 次', { hours: hoursText(s.total_minutes), n: s.visits })}
          </Text>
        </View>
        {s.titles[0] && (
          <View>
            <Text>{t('最常玩：{{name}}', { name: tt(s.titles[0].name) })}</Text>
          </View>
        )}
        {s.mechanics.length > 0 && (
          <View>
            <Text className='muted'>{t('偏好：{{list}}', { list: s.mechanics.map((m) => m.name).join(t('、')) })}</Text>
          </View>
        )}
      </View>
      <Button type='primary' onClick={doShare}>
        {t('分享报告')}
      </Button>
      {s.visits === 0 ? <View className='card center muted'>{t('这一期没有游玩记录')}</View> : <StatsBlocks stats={s} trend={false} />}
    </View>
  )
}
