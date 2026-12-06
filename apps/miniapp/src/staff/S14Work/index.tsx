import { Button, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { nav, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { TICKET_TEXT, ops, type TicketType, type WorkReport } from '@/services/ops'
import { usePageView } from '@/hooks/usePageView'

const SHANGHAI_MS = 8 * 3600 * 1000

/** 上海日期 n 天前的 YYYY-MM-DD（营业日近似；后端按营业日取数） */
function daysAgo(n: number): string {
  return new Date(Date.now() + SHANGHAI_MS - n * 86400000).toISOString().slice(0, 10)
}

/** S-14 我的工作记录（S8b spec §6）：近 7 天 / 30 天的工单、教学、检查、交接班。只读汇总，没有手工工时。 */
export default function S14Work() {
  usePageView('S-14')
  const { session } = useSession({ staff: true })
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
    <View className='page'>
      <Text className='page__title'>我的工作记录</Text>
      <View className='chips'>
        {[7, 30].map((n) => (
          <Text key={n} className={`chip ${days === n ? 'chip--on' : ''}`} onClick={() => load(n)}>
            近 {n} 天
          </Text>
        ))}
      </View>
      <View className='card'>
        <Text className='card__title'>{session?.staff?.display_name ?? '我'}</Text>
        <View className='row'>
          <Text>完成工单</Text>
          <Text>{row?.tickets_done ?? 0} 条</Text>
        </View>
        {row &&
          Object.entries(row.done_by_type).map(([k, n]) => (
            <View key={k} className='row muted'>
              <Text>· {TICKET_TEXT[k as TicketType] ?? k}</Text>
              <Text>{n}</Text>
            </View>
          ))}
        <View className='row'>
          <Text>平均处理</Text>
          <Text>{row?.avg_handle_minutes != null ? `${row.avg_handle_minutes} 分钟` : '—'}</Text>
        </View>
        <View className='row'>
          <Text>教学</Text>
          <Text>
            {row?.teach_count ?? 0} 次 · {row?.teach_players ?? 0} 人 · {row?.teach_minutes ?? 0} 分钟
          </Text>
        </View>
        {row && row.teach_titles.length > 0 && <View className='muted'>教过：{row.teach_titles.map((t) => `${t.label}×${t.count}`).join('、')}</View>}
        <View className='row'>
          <Text>检查清单勾选</Text>
          <Text>{row?.checklist_items ?? 0} 项</Text>
        </View>
        <View className='row'>
          <Text>交班 / 接班</Text>
          <Text>
            {row?.handovers_given ?? 0} / {row?.handovers_taken ?? 0}
          </Text>
        </View>
      </View>
      <View className='muted'>教学不收费，只记工作量；工作记录来自工单和检查清单，不做手工工时。</View>
      <View className='actions'>
        <Button onClick={() => nav.backOr(ROUTES.staff.S09More)}>返回</Button>
      </View>
    </View>
  )
}
