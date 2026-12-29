import { storage } from '@/adapters'
import { newIdempotencyKey } from '@/services/api'
import { createPending, type Pending, type PendingStore } from '@/services/pendingRule'

const stores = new Map<string, PendingStore>()

/** 按登录的用户分开存：后端的幂等键也按操作人区分，换人重试会被当成新的操作 */
export function pendingOf(userId: string): PendingStore {
  let store = stores.get(userId)
  if (!store) {
    const key = `pending.${userId}`
    store = createPending({
      read: () => storage.get<Pending[]>(key) ?? [],
      write: (list) => storage.set(key, list),
      makeKey: newIdempotencyKey,
      now: () => Date.now()
    })
    stores.set(userId, store)
  }
  return store
}

export const payOp = (orderId: string) => `offline:${orderId}`
export const registerOp = (tableId: string) => `register:${tableId}`
