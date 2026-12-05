import type { TrackAdapter } from './index'

export const mockTrack: TrackAdapter = {
  track(event, props = {}) {
    console.info('[track]', event, props)
  }
}
