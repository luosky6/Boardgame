import { applyAccent, DEFAULT_ACCENT, isAccent } from '@boardgame/design-tokens'
import type { components } from '@boardgame/api-client'
import { storage, theme } from '@/adapters'
import { call } from '@/services/api'

const KEY = 'ui.accent'

/** 全局强调色（S25）：先用上次记住的，避免打开时闪一下默认色；再读门店设置（免登录接口），读不到就保持不变 */
export async function loadAccent(): Promise<void> {
  const kept = storage.get<string>(KEY)
  if (isAccent(kept) && kept !== DEFAULT_ACCENT) applyAccent(kept, theme.roots())
  try {
    const { accent } = await call<components['schemas']['StoreOut']>('/api/v1/str/store', { quiet401: true })
    applyAccent(accent, theme.roots())
    storage.set(KEY, accent)
  } catch {
    // 保持现状
  }
}
