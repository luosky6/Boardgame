import Taro from '@tarojs/taro'

/** 跨端的平台接口：页面跳转、本地存储、轻提示。Taro 已处理 H5 / 小程序差异，所以不区分 mock 和 weapp。 */
export const nav = {
  to: (url: string) => Taro.navigateTo({ url }),
  /** 标签页之间切换：用 redirect，避免页面栈堆积 */
  switchTab: (url: string) => Taro.redirectTo({ url }),
  /** 替换当前页（例如 C-03 在店员模式下转到 S-06） */
  redirect: (url: string) => Taro.redirectTo({ url }),
  reLaunch: (url: string) => Taro.reLaunch({ url }),
  back: () => Taro.navigateBack(),
  /** 有上一页就返回，否则重新打开 fallback（扫码直达的页面没有上一页） */
  backOr: (fallback: string) =>
    Taro.getCurrentPages().length > 1 ? Taro.navigateBack() : Taro.reLaunch({ url: fallback })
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
  const res = await Taro.showModal({ title, content })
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
  async link(path: string): Promise<'copied' | 'menu'> {
    if (process.env.TARO_ENV === 'h5') {
      const { origin, pathname } = window.location
      await Taro.setClipboardData({ data: `${origin}${pathname}#${path}` })
      return 'copied'
    }
    await Taro.showToast({ title: '点右上角 ··· 转发给朋友', icon: 'none' })
    return 'menu'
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
  options: { method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'; data?: unknown; header?: Record<string, string> } = {}
): Promise<HttpResponse<T>> {
  const res = await Taro.request<T>({
    url: `${process.env.TARO_APP_API_ORIGIN ?? ''}${path}`,
    method: options.method ?? 'GET',
    data: options.data as Record<string, unknown> | undefined,
    header: options.header,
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
  measure: (selector: string): Promise<MeasuredRect[]> =>
    new Promise((resolve) => {
      Taro.createSelectorQuery()
        .selectAll(selector)
        .boundingClientRect()
        .exec((res) => {
          const rows = (res?.[0] ?? []) as Array<{ id: string; left: number; top: number; width: number; height: number }>
          resolve(rows.map((r) => ({ id: r.id, left: r.left, top: r.top, width: r.width, height: r.height })))
        })
    })
}
