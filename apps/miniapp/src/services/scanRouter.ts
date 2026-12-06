/**
 * 扫码路由：把扫到的码值解析成"要打开的页面"。只打开页面，不触发任何业务操作（硬性规则 7）。
 * 纯函数、无依赖，便于在 node 里直接测试（test/scan-router.test.mjs）。
 *
 * 码值格式：
 * - 桌位标签：`{public_base_url}/t/<token>`（ADR 0006）
 * - 盒子标签：`{public_base_url}/g/<token>`（S3）
 * - 写进 NFC 的链接另带 `?via=nfc`，用于区分扫码和碰 NFC（只影响埋点 entry）
 * - 订单码：`{public_base_url}/p/<支付码>`（S5a，店员出示，顾客扫码打开 C-07）
 * - 后台登录：`bg:login:<qr>`；员工邀请：`bg:invite:<code>`；顾客身份码：`bg:id:<token>`
 */
export type ScanTarget =
  | { kind: 'table'; token: string; via?: 'nfc' }
  | { kind: 'game'; token: string; via?: 'nfc' }
  | { kind: 'pay'; code: string }
  | { kind: 'adminLogin'; text: string }
  | { kind: 'invite'; text: string }
  | { kind: 'identity'; text: string }
  | { kind: 'unknown'; text: string }

const TOKEN = /^[A-Za-z0-9_-]{8,128}$/

export function parseScan(raw: string): ScanTarget {
  const text = raw.trim()
  if (text.startsWith('bg:login:')) return { kind: 'adminLogin', text }
  if (text.startsWith('bg:invite:')) return { kind: 'invite', text }
  if (text.startsWith('bg:id:')) return { kind: 'identity', text }
  // 桌位 / 盒子 / 订单链接：只认路径 /t/、/g/、/p/ + 令牌，忽略域名；查询串只认 via=nfc
  const m = /^(?:https?:\/\/[^/?#]+)?\/([tgp])\/([^/?#]+)\/?(\?[^#]*)?(?:#.*)?$/.exec(text)
  if (m && TOKEN.test(m[2])) {
    if (m[1] === 'p') return { kind: 'pay', code: m[2] }
    const target = { kind: m[1] === 't' ? 'table' : 'game', token: m[2] } as const
    return /[?&]via=nfc(&|$)/.test(m[3] ?? '') ? { ...target, via: 'nfc' } : target
  }
  return { kind: 'unknown', text }
}
