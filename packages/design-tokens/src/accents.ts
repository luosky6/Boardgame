/**
 * 全局强调色预设（S25）。店长在后台选一种，三端替换主色令牌；编号由后端保存。
 * 每种都保证白字压在主色上、主色字压在浅底上的对比度 ≥ 4.5（test/accents.test.mjs）。
 * 避开绿、橙、红：它们已用于成功、提醒、危险和桌位状态，状态色不随强调色变化。
 */
export const ACCENTS = {
  indigo: { brand: '#3F51D8', dark: '#2B3699', light: '#E6E9FB' },
  blue: { brand: '#1D63C4', dark: '#154A94', light: '#E2ECFA' },
  cyan: { brand: '#0B6E85', dark: '#084F60', light: '#DFF0F4' },
  violet: { brand: '#7040C9', dark: '#502C94', light: '#EFE8FB' },
  magenta: { brand: '#B0307F', dark: '#7F215B', light: '#FAE5F1' },
  graphite: { brand: '#374151', dark: '#1F2937', light: '#E8EBF0' }
} as const

export type Accent = keyof typeof ACCENTS
export const DEFAULT_ACCENT: Accent = 'indigo'
export const isAccent = (v: unknown): v is Accent => typeof v === 'string' && Object.keys(ACCENTS).includes(v)

/** 要覆盖的 CSS 变量；其他令牌（阴影、组件库主题）都从这几个取值 */
export function accentVars(accent: Accent): Record<string, string> {
  const c = ACCENTS[accent]
  const n = parseInt(c.brand.slice(1), 16)
  return {
    '--color-brand': c.brand,
    '--color-brand-dark': c.dark,
    '--color-brand-light': c.light,
    '--color-brand-rgb': `${n >> 16}, ${(n >> 8) & 255}, ${n & 255}`
  }
}

type Styled = { style: { setProperty(name: string, value: string): void } }

export function applyAccent(accent: Accent, targets: Styled[]): void {
  for (const [k, v] of Object.entries(accentVars(accent))) for (const el of targets) el.style.setProperty(k, v)
}
