import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { nav, toast } from '@/adapters'
import { ROUTES } from '@/routes'
import { setMode } from '@/services/mode'
import { loadSession, type SessionInfo } from '@/services/session'
import { t } from '@boardgame/i18n'

interface Options {
  /** 未登录时跳到登录页（默认 true） */
  required?: boolean
  /** 店员页面：没有店员身份时回到顾客首页 */
  staff?: boolean
  /** 店长模式页面（S20）：不是店长时回到店员工作台 */
  manager?: boolean
}

/** 页面每次显示时实时读取会话（员工被停用、权限变化能立刻反映） */
export function useSession({ required = true, staff = false, manager = false }: Options = {}) {
  const [session, setSession] = useState<SessionInfo | null>()
  useDidShow(() => {
    loadSession(true)
      .then((s) => {
        if (!s && required) {
          nav.reLaunch(ROUTES.customer.C15Login)
          return
        }
        if (s && staff && !s.staff) {
          toast(t('你不是本店员工'))
          setMode('customer')
          nav.reLaunch(ROUTES.customer.C01Home)
          return
        }
        if (s && manager && s.staff && s.staff.role_code !== 'manager') {
          toast(t('店长模式只给店长使用'))
          setMode('staff')
          nav.reLaunch(ROUTES.staff.S01Tables)
          return
        }
        setSession(s)
      })
      .catch(() => {
        toast(t('无法连接服务器'))
        setSession(null)
      })
  })
  const can = (perm: string) => !!session?.staff?.permissions.includes(perm)
  return { session, setSession, can }
}
