import { createContext, useContext, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

/** 页头右上角（H1 同一行）和内容右侧的挂载点：价格版本的"新建版本"按钮和编辑侧栏通过它渲染到定稿位置 */
export const SlotContext = createContext<{ actions: HTMLElement | null; aside: HTMLElement | null }>({ actions: null, aside: null })

export function InActions({ children }: { children: ReactNode }) {
  const { actions } = useContext(SlotContext)
  return actions ? createPortal(children, actions) : null
}

export function InAside({ children }: { children: ReactNode }) {
  const { aside } = useContext(SlotContext)
  return aside ? createPortal(children, aside) : null
}
