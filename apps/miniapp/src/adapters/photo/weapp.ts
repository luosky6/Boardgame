import { NotImplementedError } from '../errors'
import type { PhotoAdapter } from './index'

export const weappPhoto: PhotoAdapter = {
  async pick() {
    throw new NotImplementedError('photo')
  }
}
