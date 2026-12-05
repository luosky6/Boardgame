import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, getToken, setToken, unwrap, type Schemas } from './api'

export type SessionInfo = Schemas['SessionInfo']

/** 当前后台会话：资料、员工身份、权限点（每次进入页面实时读取，权限以后端校验为准） */
export function useSession() {
  const token = getToken()
  const q = useQuery({
    queryKey: ['session', token],
    enabled: !!token,
    queryFn: () => unwrap(api.GET('/api/v1/iam/auth/session')),
    retry: false,
    staleTime: 30_000
  })
  const perms = new Set(q.data?.staff?.permissions ?? [])
  return {
    token,
    session: q.data,
    loading: !!token && q.isPending,
    error: q.error,
    can: (code?: string | string[]) => !code || (Array.isArray(code) ? code.some((c) => perms.has(c)) : perms.has(code))
  }
}

export function useLogout() {
  const qc = useQueryClient()
  return async () => {
    try {
      await api.POST('/api/v1/iam/auth/logout')
    } finally {
      setToken(null)
      qc.clear()
      location.assign('/admin/login')
    }
  }
}
