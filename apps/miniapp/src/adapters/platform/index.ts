import Taro from '@tarojs/taro'
import { t } from '@boardgame/i18n'

export { layoutMode } from './layoutMode'
export type { LayoutMode } from './layoutMode'

/** 跨端的平台接口：页面跳转、本地存储、轻提示。Taro 已处理 H5 / 小程序差异，所以不区分 mock 和 weapp。 */
export const nav = {
  to: (url: string) => Taro.navigateTo({ url }),
  /** 标签页之间切换：用 redirect，避免页面栈堆积 */
  switchTab: (url: string) => Taro.redirectTo({ url }),
  /** 替换当前页（例如 C-03 在店员模式下转到 S-06） */
  redirect: (url: string) => Taro.redirectTo({ url }),
  reLaunch: (url: string) => Taro.reLaunch({ url }),
  back: () => Taro.navigateBack(),
  /** 改当前页顶栏标题（定稿：会话详情的顶栏就是「T2 · 4 人方桌」） */
  setTitle: (title: string) => Taro.setNavigationBarTitle({ title }),
  /** 有上一页就返回，否则重新打开 fallback（扫码直达的页面没有上一页） */
  backOr: (fallback: string) => (Taro.getCurrentPages().length > 1 ? Taro.navigateBack() : Taro.reLaunch({ url: fallback })),
  /** 这一页已经打开过就退回去，免得页面越叠越多；没打开过返回 false */
  backTo: (path: string): boolean => {
    const pages = Taro.getCurrentPages()
    const at = pages.findIndex((p) => (p.route || p.path || '').includes(path.replace(/^\//, '')))
    if (at < 0 || at === pages.length - 1) return false
    void Taro.navigateBack({ delta: pages.length - 1 - at })
    return true
  },
  /** 离开小程序去一个网页（店长后台）。H5 直接跳转；小程序里打不开外部网页，复制网址让用户去电脑浏览器打开 */
  async web(url: string): Promise<'opened' | 'copied'> {
    if (process.env.TARO_ENV === 'h5' && typeof window !== 'undefined') {
      window.location.assign(new URL(url, window.location.href).href)
      return 'opened'
    }
    await Taro.setClipboardData({ data: url })
    await Taro.showToast({ title: t('已复制网址，请在电脑浏览器打开'), icon: 'none' })
    return 'copied'
  }
}

export const storage = {
  get<T>(key: string): T | undefined {
    const v = Taro.getStorageSync(key)
    return v === '' ? undefined : (v as T)
  },
  set<T>(key: string, value: T) {
    Taro.setStorageSync(key, value)
  }
}

export const toast = (title: string) => Taro.showToast({ title, icon: 'none' })

/** 确认框：用户点确认返回 true */
export async function confirm(title: string, content: string): Promise<boolean> {
  // H5 的对话框按钮默认是中文「取消 / 确定」，要按界面语言传；微信小程序的按钮文字限 4 字，且由系统按手机语言显示，不传
  const buttons = process.env.TARO_ENV === 'h5' ? { cancelText: t('取消', { ctx: 'btn' }), confirmText: t('确定', { ctx: 'btn' }) } : {}
  const res = await Taro.showModal({ title, content, ...buttons })
  return res.confirm
}

/** 带输入的对话框不跨端（showModal 的 editable 只有小程序支持），所以统一用页面内输入框，这里只提供复制 */
export const clipboard = {
  set: (data: string) => Taro.setClipboardData({ data })
}

/**
 * 分享页面（RSV-08）。小程序：页面用 useShareAppMessage 提供标题和路径，这里提示用户点右上角转发；
 * H5：复制页面链接（hash 路由）。分享链接只打开页面，不触发任何操作。
 */
export const share = {
  /** 页面的完整链接（H5，用于二维码）；小程序里没有网址，返回页面路径 */
  url(path: string): string {
    if (process.env.TARO_ENV === 'h5') return `${window.location.origin}${window.location.pathname}#${path}`
    return path
  },
  async link(path: string): Promise<'copied' | 'menu'> {
    if (process.env.TARO_ENV === 'h5') {
      const { origin, pathname } = window.location
      await Taro.setClipboardData({ data: `${origin}${pathname}#${path}` })
      return 'copied'
    }
    await Taro.showToast({ title: t('点右上角 ··· 转发给朋友'), icon: 'none' })
    return 'menu'
  }
}

/**
 * 实时变化信号（S8a，ADR 0008）。H5：用 fetch 读 SSE 流（能带 Authorization 头），断线 3 秒后重连；
 * 小程序没有 SSE：每 pollSeconds 秒回调一次 'poll'，由调用方重新拉数据。返回取消订阅函数。
 */
export const realtime = {
  connect(path: string, header: Record<string, string>, onSignal: (kind: string) => void, pollSeconds = 10): () => void {
    let stopped = false
    if (process.env.TARO_ENV !== 'h5' || typeof fetch === 'undefined') {
      const timer = setInterval(() => onSignal('poll'), pollSeconds * 1000)
      return () => clearInterval(timer)
    }
    let ctrl: AbortController | undefined
    const run = async () => {
      while (!stopped) {
        ctrl = new AbortController()
        try {
          const res = await fetch(`${process.env.TARO_APP_API_ORIGIN ?? ''}${path}`, { headers: header, signal: ctrl.signal })
          if (!res.ok || !res.body) throw new Error(String(res.status))
          onSignal('connected')
          const reader = res.body.getReader()
          const decoder = new TextDecoder()
          let buf = ''
          for (;;) {
            const { value, done } = await reader.read()
            if (done) break
            buf += decoder.decode(value, { stream: true })
            let i
            while ((i = buf.indexOf('\n\n')) >= 0) {
              const block = buf.slice(0, i)
              buf = buf.slice(i + 2)
              const data = block.split('\n').find((l) => l.startsWith('data: '))
              if (data) onSignal(data.slice(6).trim())
            }
          }
        } catch {
          // 断线或无权限：稍后重连
        }
        if (!stopped) await new Promise((r) => setTimeout(r, 3000))
      }
    }
    run()
    return () => {
      stopped = true
      ctrl?.abort()
    }
  }
}

/** 提示音（常驻平板模式，S8a）：H5 用 Web Audio 短促"叮"一声；小程序用短振动。 */
export const sound = {
  ding() {
    if (process.env.TARO_ENV === 'h5' && typeof window !== 'undefined') {
      const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (!Ctx) return
      const ctx = new Ctx()
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.frequency.value = 880
      gain.gain.setValueAtTime(0.3, ctx.currentTime)
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.4)
      osc.connect(gain).connect(ctx.destination)
      osc.start()
      osc.stop(ctx.currentTime + 0.4)
      return
    }
    Taro.vibrateShort({ type: 'heavy' }).catch(() => undefined)
  }
}

export interface HttpResponse<T> {
  status: number
  data: T
}

/**
 * 跨端 HTTP 请求（Taro.request 在 H5 和小程序都能用）。
 * 注意：openapi-fetch 依赖浏览器的 fetch / Request，小程序里没有，所以小程序端不直接用它，
 * 而是用这里的 request，再用 @boardgame/api-client 导出的类型标注返回值（硬性规则 8）。
 */
export async function request<T>(
  path: string,
  options: { method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'; data?: unknown; header?: Record<string, string>; timeout?: number } = {}
): Promise<HttpResponse<T>> {
  const res = await Taro.request<T>({
    url: `${process.env.TARO_APP_API_ORIGIN ?? ''}${path}`,
    method: options.method ?? 'GET',
    data: options.data as Record<string, unknown> | undefined,
    header: options.header,
    ...(options.timeout ? { timeout: options.timeout } : {}),
    // 状态码交给调用方处理（401 回登录页、409 冲突提示等）
    dataType: 'json'
  })
  return { status: res.statusCode, data: res.data }
}

export interface MeasuredRect {
  id: string
  left: number
  top: number
  width: number
  height: number
}

/** 元素位置（相对视口），桌况拖动换桌时用来判断松手落在哪张桌卡上 */
export const layout = {
  /** 设计稿尺寸（750 宽）换成当前端的单位，给行内样式用（行内样式不会被构建自动换算） */
  px: (n: number): string => Taro.pxTransform(n),
  /** 把元素滚到页面顶上，不传就回到页面开头；等一帧让新内容先排版 */
  scrollTo: (selector?: string, smooth = true) => {
    Taro.nextTick(() => {
      Taro.pageScrollTo({ ...(selector ? { selector } : { scrollTop: 0 }), duration: smooth ? 200 : 0 }).catch(() => undefined)
    })
  },
  /** 可用窗口尺寸（真实像素） */
  viewport: (): { width: number; height: number } => {
    const w = Taro.getWindowInfo()
    return { width: w.windowWidth, height: w.windowHeight }
  },
  /** 窗口尺寸变化（旋转、拉宽浏览器）；返回取消订阅 */
  onResize: (cb: () => void): (() => void) => {
    const h = () => cb()
    Taro.onWindowResize(h)
    return () => Taro.offWindowResize(h)
  },
  /**
   * 鼠标拖动（只在 H5：电脑浏览器里没有触摸事件；小程序只有触摸，返回空操作）。
   * 在 selector 的元素上按下左键开始，之后在整个窗口里移动、松开。返回取消订阅。
   */
  onMouseDrag: (
    selector: string,
    h: { start: (x: number, y: number) => void; move: (x: number, y: number) => void; end: () => void }
  ): (() => void) => {
    if (process.env.TARO_ENV !== 'h5' || typeof document === 'undefined') return () => {}
    const el = document.querySelector(selector)
    if (!el) return () => {}
    let down = false
    const onDown = (e: Event) => {
      const m = e as MouseEvent
      if (m.button !== 0) return
      down = true
      h.start(m.clientX, m.clientY)
    }
    const onMove = (e: MouseEvent) => {
      if (down) h.move(e.clientX, e.clientY)
    }
    const onUp = () => {
      if (!down) return
      down = false
      h.end()
    }
    el.addEventListener('mousedown', onDown)
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      el.removeEventListener('mousedown', onDown)
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  },
  /**
   * 横向滚动行用鼠标拖动（只在 H5：电脑上鼠标不能像手指一样划动；小程序本来就能划，返回空操作）。
   * 拖动超过 5px 后松手不触发点击，免得拖完误开详情。返回取消订阅。
   */
  dragScrollX: (selector: string): (() => void) => {
    if (process.env.TARO_ENV !== 'h5' || typeof document === 'undefined') return () => {}
    const el = document.querySelector(selector) as HTMLElement | null
    if (!el) return () => {}
    let startX = 0
    let startLeft = 0
    let down = false
    let moved = false
    const onDown = (e: MouseEvent) => {
      if (e.button !== 0) return
      down = true
      moved = false
      startX = e.clientX
      startLeft = el.scrollLeft
      e.preventDefault() // 不选中文字、不拖图片
    }
    const onMove = (e: MouseEvent) => {
      if (!down) return
      const dx = e.clientX - startX
      if (Math.abs(dx) > 5) moved = true
      el.scrollLeft = startLeft - dx
    }
    const onUp = () => {
      down = false
    }
    const onClick = (e: MouseEvent) => {
      if (moved) {
        e.stopPropagation()
        e.preventDefault()
        moved = false
      }
    }
    el.addEventListener('mousedown', onDown)
    el.addEventListener('click', onClick, true)
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    el.style.cursor = 'grab'
    return () => {
      el.removeEventListener('mousedown', onDown)
      el.removeEventListener('click', onClick, true)
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  },
  /** 量当前页面里元素的位置；量之前页面已经离开时得到空列表 */
  measure: (selector: string): Promise<MeasuredRect[]> =>
    new Promise((resolve) => {
      if (process.env.TARO_ENV === 'h5' && typeof document !== 'undefined') {
        // 不用 Taro 的查询：它等到下一帧才找页面容器，页面正在切换时会在 Promise 之外抛错，调用处接不到
        Taro.nextTick(() => {
          const path = Taro.getCurrentInstance().page?.path
          const page = path ? document.getElementById(path) : null
          resolve(
            Array.from(page?.querySelectorAll(selector) ?? [], (el) => {
              const r = el.getBoundingClientRect()
              return { id: el.id, left: r.left, top: r.top, width: r.width, height: r.height }
            })
          )
        })
        return
      }
      Taro.createSelectorQuery()
        .selectAll(selector)
        .boundingClientRect()
        .exec((res) => {
          const rows = (res?.[0] ?? []) as Array<{ id: string; left: number; top: number; width: number; height: number }>
          resolve(rows.map((r) => ({ id: r.id, left: r.left, top: r.top, width: r.width, height: r.height })))
        })
    }),
  /** 元素大半进入屏幕、离开屏幕时各通知一次；返回停止的函数 */
  whenVisible: (id: string, onChange: (seen: boolean) => void): (() => void) => {
    if (process.env.TARO_ENV === 'h5') {
      const el = typeof document === 'undefined' ? null : document.getElementById(id)
      if (!el) return () => undefined
      const watch = new IntersectionObserver((rows) => onChange(rows[rows.length - 1].intersectionRatio >= 0.6), { threshold: [0, 0.6] })
      watch.observe(el)
      return () => watch.disconnect()
    }
    const page = Taro.getCurrentInstance().page
    if (!page) return () => undefined
    const seen = Taro.createIntersectionObserver(page, { thresholds: [0, 0.6] })
    seen.relativeToViewport().observe(`#${id}`, (r) => onChange((r.intersectionRatio ?? 0) >= 0.6))
    return () => seen.disconnect()
  }
}
