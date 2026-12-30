/**
 * 没有明确结果的写操作（S37 spec §3，纯函数，小程序和后台共用）：发送前先记下幂等键和内容，有明确结果才删掉。
 * 断网、超时时后端可能已经执行，重试必须沿用原来的键和内容，否则会重复收款、重复入桌。
 */
export interface Pending<B = unknown> {
  op: string
  key: string
  body: B
  at: number
}

export interface PendingDeps {
  read: () => Pending[]
  write: (list: Pending[]) => void
  makeKey: () => string
  now: () => number
}

/** 重试时遇到这些状态，后端还没查幂等记录就拒绝了，不能说明第一次有没有成功 */
const RETRY_UNSURE = [401, 403, 425, 429]

/** 这个错误能不能说明操作没有执行；不能说明就是结果不明 */
export function isUnsure(e: unknown, retry: boolean): boolean {
  const { status, code } = (e ?? {}) as { status?: unknown; code?: unknown }
  if (typeof status !== 'number' || status === 0 || status === 408 || status >= 500) return true
  return retry && (RETRY_UNSURE.includes(status) || code === 'PLT_IDEMPOTENCY_CONFLICT')
}

export type Send<B, R> = (body: B, key: string) => Promise<R>

export function createPending({ read, write, makeKey, now }: PendingDeps) {
  /** 正在发送的操作；值为 true 表示是在确认结果 */
  const flying = new Map<string, boolean>()
  const get = <B>(op: string) => read().find((p) => p.op === op) as Pending<B> | undefined
  const remove = (op: string) => write(read().filter((p) => p.op !== op))

  const go = async <B, R>(p: Pending<B>, retry: boolean, send: Send<B, R>): Promise<R> => {
    if (flying.has(p.op)) throw new Error(`still sending: ${p.op}`)
    flying.set(p.op, retry)
    try {
      const out = await send(p.body, p.key)
      remove(p.op)
      return out
    } catch (e) {
      if (!isUnsure(e, retry)) remove(p.op)
      throw e
    } finally {
      flying.delete(p.op)
    }
  }

  return {
    get,
    /** 要让操作人处理的记录：第一次发送还没返回时不算，确认结果的过程中仍然算 */
    unsure: <B>(op: string) => (flying.get(op) === false ? undefined : get<B>(op)),
    /** 所有要让操作人处理的记录，条件同 unsure（S52：集中列出） */
    unsureList: () => read().filter((p) => flying.get(p.op) !== false),
    /** 不再提交。正在发送时不能清除，否则结果回来前记录就没了，再提交会重复 */
    drop(op: string) {
      if (flying.has(op)) throw new Error(`still sending: ${op}`)
      remove(op)
    },
    /** 上一次还没返回；页面据此忽略重复点击 */
    busy: (op: string) => flying.has(op),
    /** 新的操作。同一个 op 有未确认的记录时不允许，页面要先让操作人处理 */
    async submit<B, R>(op: string, body: B, send: Send<B, R>): Promise<R> {
      if (get(op)) throw new Error(`unconfirmed: ${op}`)
      const p: Pending<B> = { op, key: makeKey(), body, at: now() }
      write([...read(), p])
      return go(p, false, send)
    },
    /** 确认结果：用原来的键和内容再发一次 */
    async retry<B, R>(op: string, send: Send<B, R>): Promise<R> {
      const p = get<B>(op)
      if (!p) throw new Error(`nothing to confirm: ${op}`)
      return go(p, true, send)
    }
  }
}

export type PendingStore = ReturnType<typeof createPending>
