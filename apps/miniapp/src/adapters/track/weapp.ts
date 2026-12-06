import { createBatcher } from './batcher'

/** 小程序：批量上报后端（S9a）。 */
export const weappTrack = createBatcher(false)
