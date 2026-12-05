import { NotImplementedError } from '../errors'
import type { ScanAdapter } from './index'

export const weappScan: ScanAdapter = {
  async scan() {
    throw new NotImplementedError('scan')
  },
  onNfc() {
    throw new NotImplementedError('scan.onNfc')
  }
}
