import { useQuery } from '@tanstack/react-query'
import { Tag } from 'tdesign-react'
import { api } from './api'

/** 后端健康状态（S1-AC-01） */
export function HealthTag() {
  const { data, isPending, isError } = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const { data, error } = await api.GET('/health')
      if (error || !data) throw new Error('health')
      return data
    },
    refetchInterval: 30_000
  })
  if (isPending) return <Tag>后端：检查中</Tag>
  if (isError) return <Tag theme='danger'>后端：无法连接</Tag>
  return <Tag theme='success'>后端：正常（{data.status}）</Tag>
}
