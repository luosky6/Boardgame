import { createContext, useContext, useEffect } from 'react'

/** 顶栏面包屑第二级（定稿：「规则配置 / 价格版本」）：带分页签的页面把当前页签名报上来 */
export const CrumbContext = createContext<(sub: string | undefined) => void>(() => {})

export function useCrumb(sub: string | undefined) {
  const set = useContext(CrumbContext)
  useEffect(() => {
    set(sub)
    return () => set(undefined)
  }, [set, sub])
}
