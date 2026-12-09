/**
 * 徽章素材库（S18，MBR-12 徽章）。
 *
 * 规格与定稿线性图标一致：viewBox 24×24、描边 1.8、圆角端点和拐角、无填充；只放形状，
 * 颜色由使用处的样式决定（遮罩 + currentColor / 主题变量），所以换肤不用改素材。
 * 徽章外形统一是圆章（样式里画），图形放在圆章中间；已获得用主色，未获得置灰。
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
