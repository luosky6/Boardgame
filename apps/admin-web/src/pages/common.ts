import { useMutation, useQueryClient } from '@tanstack/react-query'
import { MessagePlugin } from 'tdesign-react'
import { errorText } from '../api'

/** 写操作：成功提示并刷新相关查询，失败弹出后端给的错误信息 */
export function useWrite<A, R>(fn: (a: A) => Promise<R>, invalidate: string[][], ok = '已保存') {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      MessagePlugin.success(ok)
      invalidate.forEach((queryKey) => qc.invalidateQueries({ queryKey }))
    },
    onError: (e) => {
      MessagePlugin.error(errorText(e))
    }
  })
}

/** 展示时间统一用门店时区（硬性规则 3） */
export const fmtTime = (iso: string) =>
  new Date(iso).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })
