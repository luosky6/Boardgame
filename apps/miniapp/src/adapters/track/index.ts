/** 埋点（DAT-02，docs/data/tracking.md）。属性里禁止出现个人资料和自由文本。 */
export type TrackProps = Record<string, string | number | boolean | null>
export type TrackEntry = 'qr' | 'nfc' | 'share' | 'tab' | 'notification' | 'direct'

export interface TrackContext {
  /** 页面编号，如 C-05；不填用最近一次 page_view 的页面 */
  page_id?: string
  entry?: TrackEntry
}

export interface TrackAdapter {
  /** 设置取令牌的方法（已登录时服务端记 user_id） */
  configure(opts: { token: () => string | undefined; appVersion?: string }): void
  track(event: string, props?: TrackProps, ctx?: TrackContext): void
  /** 立即上报（离开前、测试用）；失败的留在本地下次再发 */
  flush(): Promise<void>
}
