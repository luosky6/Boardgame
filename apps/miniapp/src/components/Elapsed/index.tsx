import { Text } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { elapsed } from '@/services/timer'

interface Props {
  startedAt: string
  /** 服务端时间 − 本机时间（clockOffset） */
  offset: number
  withSeconds?: boolean
  className?: string
}

/** 已计时长（每秒或每 20 秒刷新一次显示）。费用只在后端算，这里只显示时长。 */
export default function Elapsed({ startedAt, offset, withSeconds = false, className }: Props) {
  const [now, setNow] = useState(() => Date.now() + offset)
  useEffect(() => {
    setNow(Date.now() + offset)
    const timer = setInterval(() => setNow(Date.now() + offset), withSeconds ? 1000 : 20000)
    return () => clearInterval(timer)
  }, [offset, withSeconds])
  return <Text className={className}>{elapsed(startedAt, now, withSeconds)}</Text>
}
