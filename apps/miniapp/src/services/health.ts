import type { paths } from '@boardgame/api-client'
import { request } from '@/adapters'

export type Health = paths['/health']['get']['responses'][200]['content']['application/json']

/** 后端健康状态（S1-AC-01：三端都显示） */
export async function fetchHealth(): Promise<string> {
  try {
    const res = await request<Health>('/health')
    return res.status === 200 ? `正常（${res.data.status}）` : `异常（HTTP ${res.status}）`
  } catch {
    return '无法连接'
  }
}
