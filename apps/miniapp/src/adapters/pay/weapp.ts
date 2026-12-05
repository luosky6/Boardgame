import { NotImplementedError } from '../errors'
import type { PayAdapter } from './index'

export const weappPay: PayAdapter = {
  async pay() {
    throw new NotImplementedError('pay')
  }
}
