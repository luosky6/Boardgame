import { applyAccent, isAccent, type Accent } from '@boardgame/design-tokens'
import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api, unwrap } from './api'

const KEY = 'ui.accent'

function apply(accent: Accent) {
  applyAccent(accent, [document.documentElement])
  localStorage.setItem(KEY, accent)
}

/** 启动时先用上次记住的颜色，避免闪一下默认色（S25） */
export function restoreAccent() {
  const kept = localStorage.getItem(KEY)
  if (isAccent(kept)) apply(kept)
}

/** 跟随门店设置；后台改完立即生效 */
export function useAccent(): Accent | undefined {
  const { data } = useQuery({ queryKey: ['store'], queryFn: () => unwrap(api.GET('/api/v1/str/store')) })
  const accent = data?.accent
  useEffect(() => {
    if (accent) apply(accent)
  }, [accent])
  return accent
}
