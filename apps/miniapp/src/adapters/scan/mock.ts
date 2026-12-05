import Taro from '@tarojs/taro'
import type { ScanAdapter, ScanResult } from './index'

/** 演示用码值：桌位和一份桌游实体（编号规则见 SPEC §6.4）。S3 改成读取种子数据。 */
export const DEMO_CODES = ['T001', 'T002', 'G0001-V01-C001'] as const

const listeners = new Set<(r: ScanResult) => void>()

export const mockScan: ScanAdapter = {
  async scan() {
    try {
      const res = await Taro.showActionSheet({ itemList: [...DEMO_CODES] })
      return { type: 'qr', value: DEMO_CODES[res.tapIndex] }
    } catch {
      return null // 用户取消
    }
  },
  onNfc(cb) {
    listeners.add(cb)
    return () => listeners.delete(cb)
  },
  simulateNfc(value) {
    listeners.forEach((cb) => cb({ type: 'nfc', value }))
  }
}
