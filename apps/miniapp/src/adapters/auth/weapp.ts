import { NotImplementedError } from '../errors'
import type { AuthAdapter } from './index'

export const weappAuth: AuthAdapter = {
  async login() {
    throw new NotImplementedError('auth')
  }
}
