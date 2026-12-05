import Taro from '@tarojs/taro'

/** 跨端的平台接口：页面跳转、本地存储、轻提示。Taro 已处理 H5 / 小程序差异，所以不区分 mock 和 weapp。 */
export const nav = {
  to: (url: string) => Taro.navigateTo({ url }),
  /** 标签页之间切换：用 redirect，避免页面栈堆积 */
  switchTab: (url: string) => Taro.redirectTo({ url }),
  reLaunch: (url: string) => Taro.reLaunch({ url }),
  back: () => Taro.navigateBack()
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
    header: options.header
  })
  return { status: res.statusCode, data: res.data }
}
