import { createBatcher } from './batcher'

/** 模拟模式也真正上报后端（便于本地看数据），同时输出到控制台。 */
export const mockTrack = createBatcher(true)
