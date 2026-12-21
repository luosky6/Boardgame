/**
 * 运行时替换主题变量（S25 全局强调色）。H5 写在 html 和 body 的行内样式上，覆盖令牌文件里的默认值。
 * 微信小程序没有 DOM，不能在运行时改全局变量，保持默认靛蓝；接手方可用 page-meta 的 page-style 逐页注入。
 */
export const theme = {
  /** 可以写样式的根元素；小程序返回空数组 */
  roots: (): HTMLElement[] =>
    process.env.TARO_ENV === 'h5' && typeof document !== 'undefined' ? [document.documentElement, document.body] : []
}
