/** 埋点。属性里禁止出现个人资料（docs/data/tracking.md）。 */
export type TrackProps = Record<string, string | number | boolean | null>

export interface TrackAdapter {
  track(event: string, props?: TrackProps): void
}
