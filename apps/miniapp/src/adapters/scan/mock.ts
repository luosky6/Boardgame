import { t } from '@boardgame/i18n'
import Taro from '@tarojs/taro'
import type { ScanAdapter, ScanResult } from './index'

/**
 * 模拟扫码：码值里的令牌是后端随机生成的，无法预置，所以从剪贴板或输入框读取。
 * 用法：在后台复制桌位链接、邀请码或登录码文本，再在小程序里点"扫一扫"。
 */
const listeners = new Set<(r: ScanResult) => void>()

async function readText(): Promise<string | null> {
  const prompt = (globalThis as { prompt?: (msg: string) => string | null }).prompt
  if (typeof prompt === 'function') {
    const v = prompt(t('模拟扫码：粘贴码值（桌位链接、bg:login:…、bg:invite:…、bg:id:…）'))
    return v?.trim() || null
  }
  const clip = await Taro.getClipboardData()
  return clip.data?.trim() || null
}

export const mockScan: ScanAdapter = {
  async scan() {
    try {
      const value = await readText()
      return value ? { type: 'qr', value } : null
    } catch {
      return null // 用户取消或剪贴板不可读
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
