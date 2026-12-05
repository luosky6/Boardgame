import type { TrackAdapter } from './index'

/** S9 改为批量上报后端；在那之前和 mock 一样输出到控制台，不阻塞页面。 */
export const weappTrack: TrackAdapter = {
  track(event, props = {}) {
    console.info('[track]', event, props)
  }
}
