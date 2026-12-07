/**
 * S14g 布局模式（只在 H5 生效）：auto 按屏宽选，phone 手机比例，wide 平板 / 电脑。
 * 计算在 index.html 的脚本里（要在首屏渲染前定根字号），这里只读写，并挂演示切换按钮。
 * 小程序端没有 window：get 恒为 auto，set、mountDemoSwitch 什么也不做。
 */
export type LayoutMode = 'auto' | 'phone' | 'wide'

interface LayoutApi {
  get: () => LayoutMode
  set: (m: LayoutMode) => void
}

const LABEL: Record<LayoutMode, string> = { auto: '自动', phone: '手机', wide: '平板电脑' }
const NEXT: Record<LayoutMode, LayoutMode> = { auto: 'phone', phone: 'wide', wide: 'auto' }

function api(): LayoutApi | undefined {
  if (process.env.TARO_ENV !== 'h5' || typeof window === 'undefined') return undefined
  return (window as unknown as { __bgLayout?: LayoutApi }).__bgLayout
}

export const layoutMode = {
  get: (): LayoutMode => api()?.get() ?? 'auto',
  set: (m: LayoutMode) => api()?.set(m),
  /** 演示环境的切换按钮：屏幕右侧，点一下换到下一种模式 */
  mountDemoSwitch() {
    const a = api()
    if (!a || document.getElementById('layout-switch')) return
    const el = document.createElement('div')
    el.id = 'layout-switch'
    el.className = 'layout-switch'
    el.title = '演示用：切换手机 / 平板电脑布局'
    const render = () => {
      el.textContent = `布局·${LABEL[a.get()]}`
    }
    el.addEventListener('click', () => {
      a.set(NEXT[a.get()])
      render()
    })
    render()
    window.addEventListener('resize', render)
    if (document.body) document.body.appendChild(el)
    else document.addEventListener('DOMContentLoaded', () => document.body.appendChild(el))
  }
}
