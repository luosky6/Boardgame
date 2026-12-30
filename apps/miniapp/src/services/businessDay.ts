import { businessYmd } from '@boardgame/i18n'
import type { components } from '@boardgame/api-client'
import { call } from './api'

/** 预约和营业日计算使用同一份门店设置。 */
export function storeInfo() {
  return call<components['schemas']['StoreOut']>('/api/v1/str/store', { quiet401: true })
}

/** 门店切日时刻 'HH:MM:SS'（公开接口）。"今天"按营业日算：没到这个时刻仍是前一天（S41） */
export async function dayCutoff(): Promise<string> {
  return (await storeInfo()).business_day_cutoff
}

/** 最近 n 个营业日的首尾（含今天） */
export async function recentDays(n: number, now = Date.now()): Promise<[string, string]> {
  const cutoff = await dayCutoff()
  return [businessYmd(now - (n - 1) * 86400000, cutoff), businessYmd(now, cutoff)]
}
