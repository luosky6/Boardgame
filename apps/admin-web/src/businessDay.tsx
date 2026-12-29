import { businessYmd, msToNextBusinessDay } from '@boardgame/i18n'
import { useQuery } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { Button, Loading, Space, Typography } from 'tdesign-react'
import { api, errorText, unwrap } from './api'
import { useT } from './i18n'
import { shift } from './rangeLimit'

/**
 * "今天"按门店营业日算（S41）：统计都按营业日，过了 0 点、没到切日时刻仍是前一天。
 * 外壳先读到切日时刻再显示页面；读不到就提示重试，不用自然日代替。
 */
const DayContext = createContext<string | undefined>(undefined)

export function BusinessDayProvider({ children }: { children: ReactNode }) {
  const { t } = useT()
  const store = useQuery({ queryKey: ['store'], queryFn: () => unwrap(api.GET('/api/v1/str/store')) })
  const cutoff = store.data?.business_day_cutoff
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!cutoff) return
    let timer: ReturnType<typeof setTimeout>
    const tick = () => {
      clearTimeout(timer)
      setNow(Date.now())
      timer = setTimeout(tick, msToNextBusinessDay(Date.now(), cutoff))
    }
    const wake = () => document.visibilityState === 'visible' && tick() // 休眠期间定时器不准，回来时重算
    tick()
    document.addEventListener('visibilitychange', wake)
    window.addEventListener('focus', wake)
    return () => {
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', wake)
      window.removeEventListener('focus', wake)
    }
  }, [cutoff])

  if (!cutoff) {
    if (store.isPending) return <Loading />
    return (
      <Space direction='vertical'>
        <Typography.Text>{t('读取门店设置失败：{{reason}}', { reason: errorText(store.error) })}</Typography.Text>
        <Button loading={store.isFetching} onClick={() => store.refetch()}>
          {t('重试')}
        </Button>
      </Space>
    )
  }
  return <DayContext.Provider value={businessYmd(now, cutoff)}>{children}</DayContext.Provider>
}

/** 当前营业日 YYYY-MM-DD；到切日时刻自动更新 */
export function useToday(): string {
  const day = useContext(DayContext)
  if (!day) throw new Error('useToday must be used inside BusinessDayProvider')
  return day
}

type Range = [string, string]

/**
 * 日期范围：默认近 n 天，跟着营业日走；用户自己选过就固定不动。
 * setRecent(n, 往前几天) 用于"今天""昨天""近 7 天"这类快捷按钮，同样跟着走。
 */
export function useRecentDays(n: number): [Range, (r: Range) => void, (n: number, offset?: number) => void] {
  const today = useToday()
  const [picked, setPicked] = useState<Range | { n: number; offset: number }>({ n, offset: 0 })
  const range: Range = Array.isArray(picked) ? picked : [shift(today, 1 - picked.n - picked.offset), shift(today, -picked.offset)]
  return [range, setPicked, (days, offset = 0) => setPicked({ n: days, offset })]
}
