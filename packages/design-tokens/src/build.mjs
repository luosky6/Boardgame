// 由 tokens.json 生成三份 CSS 变量文件：
//   dist/app.css     —— 本项目自己的语义变量（--bg-color-brand 等），后台用（真实像素）
//   dist/miniapp.css —— 同一套语义变量给小程序：px 数值按 750 设计稿 × 2，由 Taro 统一换算（S14h）
//   dist/nutui.css   —— 映射到 NutUI React Taro 的主题变量（小程序端）
//   dist/tdesign.css —— 映射到 TDesign 的主题变量（后台）
// 用 --check 运行时只校验映射是否完整，不写文件。
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')

export function loadTokens() {
  return JSON.parse(readFileSync(join(root, 'tokens.json'), 'utf8'))
}

/** 扁平化：{color: {brand: x}} → {"color-brand": x} */
export function flatten(tokens) {
  const out = {}
  for (const [group, values] of Object.entries(tokens)) {
    if (group.startsWith('$')) continue
    for (const [name, value] of Object.entries(values)) out[`${group}-${name}`] = value
  }
  return out
}

export const NUTUI_MAP = {
  '--nutui-color-primary': 'color-brand',
  '--nutui-color-primary-stop-1': 'color-brand',
  '--nutui-color-primary-stop-2': 'color-brand-dark',
  '--nutui-color-primary-light-pressed': 'color-brand-light',
  '--nutui-color-success': 'color-success',
  '--nutui-color-warning': 'color-warning',
  '--nutui-color-danger': 'color-danger',
  '--nutui-color-title': 'color-text-primary',
  '--nutui-color-text': 'color-text-secondary',
  '--nutui-color-text-help': 'color-text-placeholder',
  '--nutui-color-background': 'color-bg-page',
  '--nutui-color-background-overlay': 'color-bg-card',
  '--nutui-color-border': 'color-border',
  '--nutui-font-size-s': 'font-size-sm',
  '--nutui-font-size-base': 'font-size-md',
  '--nutui-font-size-l': 'font-size-lg',
  '--nutui-radius-s': 'radius-sm',
  '--nutui-radius-base': 'radius-md',
  '--nutui-radius-l': 'radius-lg',
}

export const TDESIGN_MAP = {
  '--td-brand-color': 'color-brand',
  '--td-brand-color-light': 'color-brand-light',
  '--td-brand-color-focus': 'color-brand-light',
  '--td-brand-color-hover': 'color-brand-dark',
  '--td-brand-color-active': 'color-brand-dark',
  '--td-success-color-light': 'color-success-light',
  '--td-warning-color-light': 'color-warning-light',
  '--td-error-color-light': 'color-danger-light',
  '--td-success-color': 'color-success',
  '--td-warning-color': 'color-warning',
  '--td-error-color': 'color-danger',
  '--td-text-color-primary': 'color-text-primary',
  '--td-text-color-secondary': 'color-text-secondary',
  '--td-text-color-placeholder': 'color-text-placeholder',
  '--td-bg-color-page': 'color-bg-page',
  '--td-bg-color-container': 'color-bg-card',
  '--td-border-level-1-color': 'color-border',
  '--td-font-size-body-small': 'font-size-sm',
  '--td-font-size-body-medium': 'font-size-md',
  '--td-font-size-body-large': 'font-size-lg',
  '--td-radius-small': 'radius-sm',
  '--td-radius-default': 'radius-md',
  '--td-radius-large': 'radius-lg',
  '--td-radius-extraLarge': 'radius-xl',
  '--td-shadow-1': 'shadow-card',
}

export function render(flat, map, selector = ':root, page') {
  const lines = Object.entries(map).map(([cssVar, token]) => {
    if (!(token in flat)) throw new Error(`映射 ${cssVar} 引用了不存在的令牌 ${token}`)
    return `  ${cssVar}: var(--${token}, ${flat[token]});`
  })
  return `/* 自动生成，禁止手改。来源：packages/design-tokens/tokens.json */\n${selector} {\n${lines.join('\n')}\n}\n`
}

export function renderApp(flat) {
  const lines = Object.entries(flat).map(([k, v]) => `  --${k}: ${v};`)
  return `/* 自动生成，禁止手改。来源：packages/design-tokens/tokens.json */\n:root, page {\n${lines.join('\n')}\n}\n`
}

/** 小程序样式按 750 宽设计稿写，令牌按 375 宽写：带 px 的数值翻倍，交给 pxtransform 换算 */
export function toDesignUnits(value) {
  return String(value).replace(/(-?\d*\.?\d+)px/g, (_, n) => `${Number(n) * 2}px`)
}

export function renderMiniapp(flat) {
  return renderApp(Object.fromEntries(Object.entries(flat).map(([k, v]) => [k, toDesignUnits(v)])))
}

export function build({ write = true } = {}) {
  const flat = flatten(loadTokens())
  const files = {
    'app.css': renderApp(flat),
    'miniapp.css': renderMiniapp(flat),
    'nutui.css': render(flat, NUTUI_MAP),
    'tdesign.css': render(flat, TDESIGN_MAP, ':root'),
  }
  if (write) {
    mkdirSync(join(root, 'dist'), { recursive: true })
    for (const [name, css] of Object.entries(files)) writeFileSync(join(root, 'dist', name), css)
  }
  return files
}

if (import.meta.url === `file://${process.argv[1]}`) {
  build({ write: !process.argv.includes('--check') })
  console.log(process.argv.includes('--check') ? '令牌映射完整' : '已生成 dist/*.css')
}
