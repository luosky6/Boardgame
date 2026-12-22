import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, getToken, setToken, unwrap, type Schemas } from './api'
import { pickText } from './i18n'
import { clearMenuCache, loadMenus, type MenuItem } from './menu'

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

/** 当前员工有权限看的菜单（S28b）：含隐藏的（visible 为假），导航里要自己过滤 */
export function useMenus() {
  const { token, session } = useSession()
  const userId = session?.user.id
  return useQuery({
    queryKey: ['menus', token, userId],
    enabled: !!token && !!session?.staff,
    queryFn: () =>
      loadMenus(() => unwrap(api.GET('/api/v1/iam/menus/mine', { params: { query: { client: 'ADMIN' } } })), sessionStorage, userId ?? ''),
    retry: 1,
    staleTime: 30_000
  })
}

export const menuTitle = (m: Pick<MenuItem, 'title' | 'title_en' | 'title_ja'>) => pickText({ zh: m.title, en: m.title_en, ja: m.title_ja })
export const menuSummary = (m: Pick<MenuItem, 'summary' | 'summary_en' | 'summary_ja'>) =>
  pickText({ zh: m.summary, en: m.summary_en, ja: m.summary_ja })

export function useLogout() {
  const qc = useQueryClient()
  return async () => {
    try {
      await api.POST('/api/v1/iam/auth/logout')
    } finally {
      setToken(null)
      clearMenuCache(sessionStorage)
      qc.clear()
      location.assign('/admin/login')
    }
  }
}
