import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Alert, Button, MessagePlugin, Space } from 'tdesign-react'
import { newIdempotencyKey } from '@boardgame/api-client'
import { createPending, type Pending, type PendingStore } from '@boardgame/api-client/src/pending'
import { errorText } from './api'
import { useT } from './i18n'
import { fmtTime } from './pages/common'
import { useSession } from './session'

const stores = new Map<string, PendingStore>()

/** 没收到结果的写操作按登录的店员分开存在本机：后端的幂等键也按操作人区分（S37、S38） */
function pendingOf(userId: string): PendingStore {
  let store = stores.get(userId)
  if (!store) {
    const key = `admin.pending.${userId}`
    store = createPending({
      read: () => JSON.parse(localStorage.getItem(key) ?? '[]') as Pending[],
      write: (list) => localStorage.setItem(key, JSON.stringify(list)),
      makeKey: newIdempotencyKey,
      now: () => Date.now()
    })
    stores.set(userId, store)
  }
  return store
}

interface Options<B, R> {
  /** 同一个 op 同时只能有一个未确认的操作，例如 `wallet:<用户 ID>` */
  op: string
  send: (body: B, idempotencyKey: string) => Promise<R>
  /** 给人看的内容，例如“调整储值 +¥10.00” */
  text: (body: B) => string
  /** 后台现在的情况，不再提交之前给操作人核对；读不到就抛错 */
  current: (body: B) => Promise<string>
  invalidate: string[][]
  done: (out: R, body: B) => string
}

/**
 * 重复提交会多花钱或多记账的写操作（S38 spec §3）：没收到结果时先确认上一次，才能提交新的。
 * 对话框里 `notice` 不为空时只显示它，不显示表单和确认按钮。
 */
export function useSafeWrite<B, R>({ op, send, text, current, invalidate, done }: Options<B, R>) {
  const { t } = useT()
  const { session } = useSession()
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  /** 点了“不再提交”之后读到的后台情况，等操作人确定 */
  const [dropping, setDropping] = useState<{ op: string; now: string }>()
  const store = session ? pendingOf(session.user.id) : undefined
  const unsure = store?.unsure<B>(op)

  const settle = async (body: B, sending: Promise<R>, onDone: () => void) => {
    setBusy(true)
    try {
      const out = await sending
      MessagePlugin.success(done(out, body))
      invalidate.forEach((queryKey) => qc.invalidateQueries({ queryKey }))
      onDone()
    } catch (e) {
      if (store?.get(op)) MessagePlugin.warning(t('没有收到结果，请先确认'))
      else {
        MessagePlugin.error(errorText(e))
        // 被拒绝多半是数据已经变了：换成最新的再核对（S51）
        invalidate.forEach((queryKey) => qc.invalidateQueries({ queryKey }))
      }
    } finally {
      setBusy(false)
    }
  }
  const submit = (body: B, onDone: () => void) => {
    if (!store) return
    if (store.busy(op)) return void MessagePlugin.warning(t('正在提交，请稍候'))
    return settle(body, store.submit(op, body, send), onDone)
  }
  const retry = () => {
    if (!store || !unsure || busy || store.busy(op)) return
    return settle(unsure.body, store.retry(op, send), () => undefined)
  }
  /** 读后台现在的情况；确定时再读一次，和刚才看到的不一样就让操作人重新核对，一样才清除 */
  const check = async (confirmed?: string) => {
    if (!store || !unsure || busy) return
    if (store.busy(op)) return void MessagePlugin.warning(t('正在提交，请稍候'))
    setBusy(true)
    try {
      const now = await current(unsure.body)
      if (confirmed === now && !store.busy(op) && store.get(op)?.key === unsure.key) {
        store.drop(op)
        setDropping(undefined)
      } else {
        if (confirmed !== undefined) MessagePlugin.warning(t('后台的情况刚刚变了，请重新核对'))
        setDropping({ op, now })
      }
      invalidate.forEach((queryKey) => qc.invalidateQueries({ queryKey }))
    } catch (e) {
      MessagePlugin.error(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const notice = unsure ? (
    <Space direction='vertical' style={{ width: '100%' }}>
      <Alert
        theme='warning'
        message={t('{{time}} 提交的“{{text}}”没有收到结果，可能已经生效。点“确认结果”：已经生效的不会重复执行，没有生效的会现在执行。', {
          time: fmtTime(new Date(unsure.at).toISOString()),
          text: text(unsure.body)
        })}
      />
      {dropping?.op !== op ? (
        <Space>
          <Button theme='primary' loading={busy} onClick={retry}>
            {t('确认结果')}
          </Button>
          <Button variant='outline' disabled={busy} onClick={() => check()}>
            {t('不再提交')}
          </Button>
        </Space>
      ) : (
        <>
          <span>
            {dropping.now} {t('确定后清除提示，不再提交这一次。')}
          </span>
          <Space>
            <Button theme='danger' loading={busy} onClick={() => check(dropping.now)}>
              {t('确定不再提交')}
            </Button>
            <Button variant='outline' disabled={busy} onClick={() => setDropping(undefined)}>
              {t('返回')}
            </Button>
          </Space>
        </>
      )}
    </Space>
  ) : null

  return { submit, busy, notice }
}
