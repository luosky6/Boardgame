import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import { tt, useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { errorText } from '@/services/api'
import { TICKET_TEXT, ops, type TicketType, type WorkReport } from '@/services/ops'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const SHANGHAI_MS = 8 * 3600 * 1000

/** 上海日期 n 天前的 YYYY-MM-DD（营业日近似；后端按营业日取数） */
function daysAgo(n: number): string {
  return new Date(Date.now() + SHANGHAI_MS - n * 86400000).toISOString().slice(0, 10)
}

/** S-14 我的工作记录（S8b spec §6）：近 7 天 / 30 天的工单、教学、检查、交接班。只读汇总，没有手工工时。 */
export default function S14Work() {
  usePageView('S-14')
  const { t } = useT()
  useSession({ staff: true })
  const [days, setDays] = useState(7)
  const [rep, setRep] = useState<WorkReport>()

  const load = async (n: number) => {
    setDays(n)
    try {
      setRep(await ops.myWork(daysAgo(n - 1), daysAgo(0)))
    } catch (e) {
      toast(errorText(e))
    }
  }
  useDidShow(() => load(days))

  const row = rep?.rows[0]
  return (
    <View className='page s14'>
      <View className='seg seg--dark'>
        {[1, 7, 30].map((n) => (
          <Text key={n} className={`seg__item ${days === n ? 'seg__item--active' : ''}`} onClick={() => load(n)}>
            {n === 1 ? t('今天') : t('近 {{n}} 天', { n })}
          </Text>
        ))}
      </View>
      <View className='stats stats--2' style={{ marginBottom: '12px' }}>
        <View className='stats__cell'>
          <Text className='stats__k'>{t('完成工单')}</Text>
          <Text className='stats__v'>
            {row?.tickets_done ?? 0}
            <Text className='stats__u'>{t('个')}</Text>
          </Text>
        </View>
        <View className='stats__cell'>
          <Text className='stats__k'>{t('平均处理')}</Text>
          <Text className='stats__v'>
            {row?.avg_handle_minutes ?? '—'}
            {row?.avg_handle_minutes != null && <Text className='stats__u'>{t('分钟')}</Text>}
          </Text>
        </View>
        <View className='stats__cell'>
          <Text className='stats__k'>{t('检查清单勾选')}</Text>
          <Text className='stats__v'>
            {row?.checklist_items ?? 0}
            <Text className='stats__u'>{t('项')}</Text>
          </Text>
        </View>
        <View className='stats__cell'>
          <Text className='stats__k'>{t('交班 / 接班')}</Text>
          <Text className='stats__v'>
            {row?.handovers_given ?? 0} / {row?.handovers_taken ?? 0}
            <Text className='stats__u'>{t('次')}</Text>
          </Text>
        </View>
      </View>
      {row && Object.keys(row.done_by_type).length > 0 && (
        <View className='list'>
          <View className='list__head'>
            <Text>{t('工单按类型')}</Text>
          </View>
          {Object.entries(row.done_by_type).map(([k, n]) => (
            <View key={k} className='kv'>
              <Text className='kv__k'>{TICKET_TEXT[k as TicketType] ? t(TICKET_TEXT[k as TicketType]) : k}</Text>
              <Text className='kv__v'>{n}</Text>
            </View>
          ))}
        </View>
      )}
      <View className='list'>
        <View className='list__head'>
          <View>
            <Text className='s14__tt'>{t('教学')}</Text>
            <Text className='s14__tc'>{t('共 {{n}} 次', { n: row?.teach_count ?? 0 })}</Text>
          </View>
          <Text className='muted'>
            {t('{{count}} 人', { count: row?.teach_players ?? 0 })} · {t('{{count}} 分钟', { count: row?.teach_minutes ?? 0 })}
          </Text>
        </View>
        {row?.teach_titles.map((it) => (
          <View key={it.label} className='kv'>
            <Text className='kv__k'>{tt(it.label)}</Text>
            <Text className='kv__v s14__count'>× {it.count}</Text>
          </View>
        ))}
      </View>
      <View className='note'>
        {t('教学不收费，只记工作量；工作记录来自工单和检查清单，不做手工工时。')}
      </View>
    </View>
  )
}
