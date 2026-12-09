/**
 * 徽章素材库（S18，MBR-12 徽章）。
 *
 * 规格与定稿线性图标一致：viewBox 24×24、描边 1.8、圆角端点和拐角、无填充；只放形状，
 * 颜色由使用处的样式决定（遮罩 + currentColor / 主题变量），所以换肤不用改素材。
 * 图案放进奖章外框（下方 medalSvg）：外形按徽章类型，颜色按级别，见下方说明。
 *
 * 新增素材：只加不删、不改已有名字（徽章定义里存的是名字）；每个素材写清楚适合的徽章。
 */
export interface BadgeArt {
  /** 中文名，后台选择素材时显示 */
  label: string
  /** 适合什么徽章 */
  hint: string
  paths: string
}

export const BADGE_ART = {
  door: {
    label: '推门',
    hint: '第一次到店',
    paths: '<path d="M6 21V4.5A1.5 1.5 0 017.5 3h9A1.5 1.5 0 0118 4.5V21"/><path d="M3 21h18"/><circle cx="14.5" cy="12.5" r=".6"/>'
  },
  stamp: {
    label: '打卡',
    hint: '到店天数',
    paths: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/><path d="M9 15l2 2 4-4"/>'
  },
  home: {
    label: '老地方',
    hint: '常来的老朋友',
    paths: '<path d="M4 11l8-7 8 7"/><path d="M6 10v10h12V10"/><path d="M12 17.5s-3-1.7-3-3.8a1.5 1.5 0 013-.7 1.5 1.5 0 013 .7c0 2.1-3 3.8-3 3.8z"/>'
  },
  flame: {
    label: '火苗',
    hint: '连续到店、活跃',
    paths: '<path d="M12 21a6 6 0 006-6c0-4.2-3.2-6.3-4.3-10.5C11.4 6.6 10.6 8.6 10.8 10.8 9.6 10 9.1 8.8 9 7.6 7.2 9.5 6 12 6 15a6 6 0 006 6z"/>'
  },
  moon: {
    label: '月亮',
    hint: '夜场常客',
    paths: '<path d="M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z"/>'
  },
  meeple: {
    label: '小人棋子',
    hint: '玩过的作品数',
    paths: '<path d="M12 3a2.5 2.5 0 012.5 2.5c0 .9-.4 1.6-1 2.1 2.6.4 6.5 1.4 6.5 3.4 0 1.3-2.1 1.4-3.6 1.1L19 19.5h-4.6L12 16.2l-2.4 3.3H5l2.6-7.4C6.1 12.4 4 12.3 4 11c0-2 3.9-3 6.5-3.4-.6-.5-1-1.2-1-2.1A2.5 2.5 0 0112 3z"/>'
  },
  boxes: {
    label: '一摞桌游',
    hint: '玩过很多款、桌游百科',
    paths: '<rect x="4" y="15" width="16" height="5" rx="1"/><rect x="6" y="9.5" width="12" height="5.5" rx="1"/><rect x="8" y="4" width="8" height="5.5" rx="1"/>'
  },
  dice: {
    label: '骰子',
    hint: '运气、骰子类',
    paths: '<rect x="4" y="4" width="16" height="16" rx="3"/><circle cx="8.5" cy="8.5" r=".6"/><circle cx="15.5" cy="15.5" r=".6"/><circle cx="12" cy="12" r=".6"/><circle cx="15.5" cy="8.5" r=".6"/><circle cx="8.5" cy="15.5" r=".6"/>'
  },
  cards: {
    label: '卡牌',
    hint: '卡牌类、构筑类',
    paths: '<rect x="4" y="7" width="11" height="14" rx="2"/><path d="M8.5 3.5H18a2 2 0 012 2V17"/>'
  },
  magnifier: {
    label: '放大镜',
    hint: '推理、阵营',
    paths: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M20 20l-4.6-4.6"/><path d="M8.8 9a1.8 1.8 0 113 1.4c-.5.3-.8.6-.8 1.1"/><path d="M11 13.6h.01"/>'
  },
  rings: {
    label: '双环',
    hint: '合作、团队',
    paths: '<circle cx="9" cy="12" r="5"/><circle cx="15" cy="12" r="5"/>'
  },
  pawn: {
    label: '兵',
    hint: '策略、区域控制',
    paths: '<circle cx="12" cy="6" r="2.5"/><path d="M10 9h4l1.2 6H8.8z"/><path d="M6.5 20h11l-1.3-5H7.8z"/>'
  },
  coins: {
    label: '金币',
    hint: '经济、拍卖竞价',
    paths: '<ellipse cx="10" cy="7" rx="6" ry="2.5"/><path d="M4 7v4c0 1.4 2.7 2.5 6 2.5s6-1.1 6-2.5V7"/><path d="M8 15.6c.6.1 1.3.2 2 .2 3.3 0 6-1.1 6-2.5M14 17.6c3.3 0 6-1.1 6-2.5v-4c0-1-1.4-1.9-3.5-2.3"/>'
  },
  comment: {
    label: '点评',
    hint: '评分次数',
    paths: '<path d="M4 5.5A1.5 1.5 0 015.5 4h13A1.5 1.5 0 0120 5.5v9a1.5 1.5 0 01-1.5 1.5H9l-5 4z"/><path d="M12 6.8l1 2 2.2.3-1.6 1.5.4 2.2-2-1-2 1 .4-2.2-1.6-1.5 2.2-.3z"/>'
  },
  sprout: {
    label: '新芽',
    hint: '新手、入门',
    paths: '<path d="M12 21v-9"/><path d="M12 12c0-4 3-6.5 7.5-6.5 0 4-3 6.5-7.5 6.5z"/><path d="M12 14.5c0-3-2.3-5.2-6.5-5.2 0 3 2.3 5.2 6.5 5.2z"/>'
  },
  gift: {
    label: '礼物',
    hint: '邀请好友',
    paths: '<rect x="4" y="9" width="16" height="11" rx="1.5"/><path d="M3 9h18M12 9v11"/><path d="M12 9c-2.2 0-4-1-4-2.8a1.8 1.8 0 014-.6 1.8 1.8 0 014 .6C16 8 14.2 9 12 9z"/>'
  },
  trophy: {
    label: '奖杯',
    hint: '对局胜场、高门槛',
    paths: '<path d="M8 4h8v5a4 4 0 01-8 0z"/><path d="M8 6H5.5A2.5 2.5 0 008 10.4M16 6h2.5A2.5 2.5 0 0116 10.4"/><path d="M12 13v4M8.5 20h7M10 17h4v3h-4z"/>'
  },
  crown: {
    label: '王冠',
    hint: '最高等级',
    paths: '<path d="M4 18h16"/><path d="M5 18L4 8l4.8 3.6L12 5.5l3.2 6.1L20 8l-1 10"/>'
  },
  star: {
    label: '星星',
    hint: '通用',
    paths: '<path d="M12 4l2.5 5 5.5.8-4 3.9.9 5.5-4.9-2.6-4.9 2.6.9-5.5-4-3.9 5.5-.8z"/>'
  }
} satisfies Record<string, BadgeArt>

export type BadgeArtName = keyof typeof BADGE_ART

/** 徽章定义没有选素材（或者素材名不认识）时，按徽章类型给默认素材 */
export const DEFAULT_ART_BY_KIND: Record<string, BadgeArtName> = {
  VISITS: 'stamp',
  TITLES_PLAYED: 'meeple',
  MECHANIC: 'pawn',
  RATINGS: 'comment'
}

export function artOf(icon: string | null | undefined, kind: string): BadgeArtName {
  if (icon && icon in BADGE_ART) return icon as BadgeArtName
  return DEFAULT_ART_BY_KIND[kind] ?? 'star'
}

/** 用作遮罩的 SVG 数据 URI（黑色描边，实际颜色由 background-color 决定），写法同小程序 components/Icon */
export function badgeArtUri(name: BadgeArtName): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${BADGE_ART[name].paths}</svg>`
  return `url("data:image/svg+xml;utf8,${encodeURIComponent(svg)}")`
}

/**
 * ---------- 奖章 ----------
 * 徽章奖章（S18，MBR-11）：把素材图案放进奖章外框，按级别上色，输出完整 SVG。
 *
 * 设计定稿（2026-12-09 用户选定"克制细线 + 雾面金属"）：
 * - 外形按徽章类型：到店 = 盾牌，玩过的作品 / 机制 = 圆角六边形，其他 = 圆章；
 * - 两条细线（外框 + 内衬）+ 浅雾面底色，图案细线居中；
 * - 分级徽章：一级铜、二级银、三级金，底部 1~3 颗小圆点；三级再加两条细绶带和顶部小星；
 * - 单级徽章用主色，不画圆点；未获得一律置灰；
 * - 平涂用于列表等小尺寸；光泽（极淡的上亮下暗 + 一道高光）只用于大图（获得详情），这是设计规范里唯一允许的渐变。
 * 颜色只在 MEDAL_COLORS 一处定义（docs/ui/design-system.md「徽章奖章」），页面不要自己写颜色。
 */

export interface MedalColor {
  /** 底色 */
  field: string
  /** 外框、内衬、圆点、绶带 */
  ring: string
  /** 图案线条 */
  ink: string
  /** 光泽版顶部的亮色 */
  hi: string
}

export const MEDAL_COLORS = {
  bronze: { field: '#F3E3D6', ring: '#B9825B', ink: '#7E4C2A', hi: '#FFF8F2' },
  silver: { field: '#E9EDF2', ring: '#97A2B2', ink: '#4F5A6B', hi: '#FFFFFF' },
  gold: { field: '#F8ECCB', ring: '#C9A04A', ink: '#86621A', hi: '#FFFCF2' },
  brand: { field: '#E6E9FB', ring: '#7F8CE4', ink: '#3F51D8', hi: '#FFFFFF' },
  off: { field: '#F4F5F7', ring: '#D7DBE1', ink: '#B5BCC7', hi: '#FFFFFF' }
} satisfies Record<string, MedalColor>

export type MedalShape = 'circle' | 'hex' | 'shield'

export const MEDAL_SHAPE_BY_KIND: Record<string, MedalShape> = {
  VISITS: 'shield',
  TITLES_PLAYED: 'hex',
  MECHANIC: 'hex'
}

export const TIER_NAMES = ['', '铜', '银', '金'] as const

export interface MedalInput {
  icon?: string | null
  kind: string
  /** 已获得的级别，0 = 未获得 */
  tier: number
  /** 一共几级（1 = 单级徽章） */
  levels: number
  /** 光泽版：只用于大图 */
  sheen?: boolean
}

/** 级别对应的颜色键：未获得置灰；单级徽章用主色；分级徽章 1~3 级铜银金 */
export function medalTone(tier: number, levels: number): keyof typeof MEDAL_COLORS {
  if (tier <= 0) return 'off'
  if (levels <= 1) return 'brand'
  return (['bronze', 'silver', 'gold'] as const)[Math.min(tier, 3) - 1]
}

const f = (n: number) => n.toFixed(2)
const pt = (r: number, a: number, cx = 32, cy = 32): [number, number] => [cx + r * Math.cos(a), cy + r * Math.sin(a)]

function roundedPolygon(n: number, r: number, rad: number, rot: number): string {
  const v = Array.from({ length: n }, (_, i) => pt(r, rot + (i * 2 * Math.PI) / n))
  let d = ''
  for (let i = 0; i < n; i++) {
    const p = v[i]
    const a = v[(i + n - 1) % n]
    const b = v[(i + 1) % n]
    const la = Math.hypot(a[0] - p[0], a[1] - p[1])
    const lb = Math.hypot(b[0] - p[0], b[1] - p[1])
    const s = [p[0] + ((a[0] - p[0]) / la) * rad, p[1] + ((a[1] - p[1]) / la) * rad]
    const e = [p[0] + ((b[0] - p[0]) / lb) * rad, p[1] + ((b[1] - p[1]) / lb) * rad]
    d += `${i ? 'L' : 'M'}${f(s[0])} ${f(s[1])}Q${f(p[0])} ${f(p[1])} ${f(e[0])} ${f(e[1])}`
  }
  return d + 'Z'
}

function shield(scale: number): string {
  const x = (v: number) => f(32 + (v - 32) * scale)
  const y = (v: number) => f(32 + (v - 32) * scale)
  return `M${x(32)} ${y(5)}C${x(40)} ${y(8.5)} ${x(47)} ${y(10)} ${x(53)} ${y(10)}V${y(30)}C${x(53)} ${y(44)} ${x(44)} ${y(53.5)} ${x(32)} ${y(59)}C${x(20)} ${y(53.5)} ${x(11)} ${y(44)} ${x(11)} ${y(30)}V${y(10)}C${x(17)} ${y(10)} ${x(24)} ${y(8.5)} ${x(32)} ${y(5)}Z`
}

const OUTLINES: Record<MedalShape, { outer: string; inner: string; cy: number; pipR: number }> = {
  circle: { outer: '<circle cx="32" cy="32" r="28"/>', inner: '<circle cx="32" cy="32" r="24.6"/>', cy: 32, pipR: 21.3 },
  hex: {
    outer: `<path d="${roundedPolygon(6, 29.5, 4, -Math.PI / 2)}"/>`,
    inner: `<path d="${roundedPolygon(6, 25.8, 3.4, -Math.PI / 2)}"/>`,
    cy: 32,
    pipR: 22.3
  },
  shield: { outer: `<path d="${shield(1)}"/>`, inner: `<path d="${shield(0.875)}"/>`, cy: 30.5, pipR: 21.5 }
}

/** 完整的奖章 SVG（viewBox 64×64） */
export function medalSvg({ icon, kind, tier, levels, sheen = false }: MedalInput): string {
  const shape = MEDAL_SHAPE_BY_KIND[kind] ?? 'circle'
  const c: MedalColor = MEDAL_COLORS[medalTone(tier, levels)]
  const o = OUTLINES[shape]
  const top = tier >= 3 && levels >= 3
  const fill = sheen ? 'url(#s)' : c.field
  const defs = sheen
    ? `<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c.hi}"/><stop offset="1" stop-color="${c.field}"/></linearGradient></defs>`
    : ''
  const ribbon = top
    ? `<path d="M25.5 50.5L22 61l4.6-2.2 2.6 3.7 2.4-9.3M38.5 50.5L42 61l-4.6-2.2-2.6 3.7-2.4-9.3" fill="${c.ring}" fill-opacity=".55" stroke="${c.ring}" stroke-width=".9" stroke-linejoin="round"/>`
    : ''
  const outer = o.outer.replace('/>', ` fill="${fill}" stroke="${c.ring}" stroke-width="1.6"/>`)
  const inner = o.inner.replace('/>', ` fill="none" stroke="${c.ring}" stroke-width=".8"/>`)
  const highlight =
    sheen && shape === 'circle' ? '<path d="M12.5 24A20.5 20.5 0 0124 11.8" fill="none" stroke="#fff" stroke-width="1.4" stroke-linecap="round" opacity=".9"/>' : ''
  const star = top ? `<path d="M32 1.2l.9 2.3 2.3.9-2.3.9-.9 2.3-.9-2.3-2.3-.9 2.3-.9z" fill="${c.ring}"/>` : ''
  const s = 1.02
  const gy = o.cy - 1
  const glyph = `<g transform="translate(${f(32 - 12 * s)} ${f(gy - 12 * s)}) scale(${s})" fill="none" stroke="${c.ink}" stroke-width="${f(1.75 / s)}" stroke-linecap="round" stroke-linejoin="round">${BADGE_ART[artOf(icon, kind)].paths}</g>`
  const n = levels > 1 ? Math.max(tier, 0) : 0
  const pips = Array.from({ length: n }, (_, i) => {
    const [x, y] = pt(o.pipR, Math.PI / 2 + (i - (n - 1) / 2) * 0.2, 32, o.cy)
    return `<circle cx="${f(x)}" cy="${f(y)}" r="1.25" fill="${c.ring}"/>`
  }).join('')
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">${defs}${ribbon}${outer}${inner}${highlight}${star}${glyph}${pips}</svg>`
}

/** CSS background-image 用的数据 URI */
export function medalUri(input: MedalInput): string {
  return `url("data:image/svg+xml;utf8,${encodeURIComponent(medalSvg(input))}")`
}
