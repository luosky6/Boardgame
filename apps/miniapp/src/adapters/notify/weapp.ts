import { NotImplementedError } from '../errors'
import type { NotifyAdapter } from './index'

export const weappNotify: NotifyAdapter = {
  async requestSubscribe() {
    throw new NotImplementedError('notify')
  }
}
