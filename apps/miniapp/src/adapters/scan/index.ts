/** 扫码 / NFC 适配器。读到的码只用来打开页面，不能直接触发业务操作（硬性规则 7）。 */
export interface ScanResult {
  type: 'qr' | 'nfc'
  value: string
}

export interface ScanAdapter {
  scan(): Promise<ScanResult | null>
  /** 订阅碰卡，返回取消订阅函数 */
  onNfc(cb: (result: ScanResult) => void): () => void
  /** 仅 mock：模拟一次碰卡 */
  simulateNfc?(value: string): void
}
