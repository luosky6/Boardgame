import { useMutation, useQueryClient } from '@tanstack/react-query'
import { MessagePlugin } from 'tdesign-react'
import { errorText } from '../api'
import { getLang, t } from '@boardgame/i18n'

/** 写操作：成功提示并刷新相关查询，失败弹出后端给的错误信息 */
export function useWrite<A, R>(fn: (a: A) => Promise<R>, invalidate: string[][], ok?: string | ((r: R) => string)) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => {
      MessagePlugin.success(typeof ok === 'function' ? ok(r) : ok ? t(ok) : t('已保存'))
      invalidate.forEach((queryKey) => qc.invalidateQueries({ queryKey }))
    },
    onError: (e) => {
      MessagePlugin.error(errorText(e))
    }
  })
}

/** 展示时间统一用门店时区（硬性规则 3） */
const LOCALES = { zh: 'zh-CN', en: 'en-GB', ja: 'ja-JP' } as const
export const fmtTime = (iso: string) =>
  new Date(iso).toLocaleString(LOCALES[getLang()], { timeZone: 'Asia/Shanghai', hour12: false })
