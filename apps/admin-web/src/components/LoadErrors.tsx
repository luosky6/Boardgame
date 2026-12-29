import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useSyncExternalStore } from 'react'
import { Button } from 'tdesign-react'
import { ApiError, errorText } from '../api'
import { useT } from '../i18n'
import { isLoadFailure } from '../loadState'

/** 当前页面有内容没读出来时，在页面顶部提醒（S47）：否则空列表和 0 会被当成真的没有 */
export function LoadErrors() {
  const { t } = useT()
  const client = useQueryClient()
  const cache = client.getQueryCache()
  const failed = () => cache.getAll().filter((q) => q.getObserversCount() > 0 && isLoadFailure(q.state.error))
  const subscribe = useCallback((cb: () => void) => cache.subscribe(cb), [cache])
  const reason = useSyncExternalStore(subscribe, () => {
    const first = failed()[0]
    if (!first) return ''
    // 请求没有发到服务器时浏览器只给英文报错
    return first.state.error instanceof ApiError ? errorText(first.state.error) : t('连不上服务器，请检查网络')
  })
  if (!reason) return null
  return (
    <div className='app-load-error' role='alert'>
      <span>{t('有内容没有读出来，页面上的 0 或空列表可能不准确。原因：{{reason}}', { reason })}</span>
      <Button size='small' variant='outline' onClick={() => failed().forEach((q) => void client.refetchQueries({ queryKey: q.queryKey, exact: true }))}>
        {t('重试')}
      </Button>
    </div>
  )
}
