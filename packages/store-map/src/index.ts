/**
 * 门店立体地图（S14h，按 C-01 定稿重画；顾客首页和后台 M-01 共用）：把 S14b 的地图元素换成一组绝对定位的面片，
 * 两端的组件只负责把面片画出来（小程序用 View，后台用 div）。纯函数，不碰平台接口，方便单测。
 *
 * 画法与定稿一致：木地板楼板；北、西两侧是高墙，南、东两侧只画矮墙沿（切开看进去），室内隔墙是磨砂玻璃；
 * 桌游墙是白橡木格子柜，每格平放几摞桌游盒；前台是炭灰柜台；桌子统一原色，状态只靠桌面光圈和浮动桌签；
 * 椅子按桌位容量摆一圈，不画人（privacy.md：地图只显示桌位状态）。
 */

// ---------- 地图元素（S14b） ----------

export interface MapElement {
  id: string
  kind: string
  ref_id?: string | null
  label?: string | null
  x: number
  y: number
  w: number
  h: number
  floor?: string
  shape?: string | null
  rotation?: number
}

/** 区域在最底层，然后墙、窗、门，再家具，文字最上 */
const LAYER: Record<string, number> = { ROOM: 0, WALL: 1, WINDOW: 2, DOOR: 2, SHELF: 3, DESK: 3, PLANT: 3, STAIRS: 3, TABLE: 4, LABEL: 5 }

/** 某一层的元素，按绘制顺序排好（同层内保持原顺序） */
export function floorElements<T extends MapElement>(elements: T[], floor: string): T[] {
  return elements
    .map((e, i) => ({ e, i }))
    .filter(({ e }) => (e.floor ?? '1F') === floor)
    .sort((a, b) => (LAYER[a.e.kind] ?? 3) - (LAYER[b.e.kind] ?? 3) || a.i - b.i)
    .map(({ e }) => e)
}

// ---------- 场景面片 ----------

export type Style = Record<string, string>

export interface Piece {
  key: string
  style: Style
  /** 面片里再画的小块（桌游墙格子里的盒子、植物叶片） */
  kids?: Style[]
  /** 可以点的桌面：对应的桌位 id */
  table?: string
  /** 浮动标签（桌签、楼梯口、楼层签） */
  /** 标签：bg 为空是地面文字（房间名）；num 是平面图里直接写在桌面上的桌号（颜色即状态，不带气泡） */
  chip?: { code: string; text: string; bg: string; size?: number; num?: { color: string } }
}

export interface SceneTable {
  id: string
  short_code: string
  status: 'FREE' | 'BUSY' | 'HELD' | 'OFF'
  capacity: number
  /** 匿名在桌人数（S14h）：前几把椅子变蓝并画小人，超过座位数的不再加画 */
  people?: number
}

/** 观察角度：和定稿一样俯 56°、转 32° */
export const RX = 56
export const RZ = -32

const WALL_H = 30
const CURB_H = 4
const GLASS_H = 20
const SHELF_H = 34
const DESK_H = 14
const TABLE_Z = 12
const CHAIR = 10
const CHAIR_GAP = 7
/** 有人坐的椅子、小人的衣服和头 */
const SEAT_ON = '#A9B4F2'
/** 棋子：主色、高光、暗部 */
export const PAWN = ['#E4572E', '#F7A389', '#A8381A'] as const

const C = {
  wallTop: '#2A3140',
  wallS: 'linear-gradient(0deg,#D9DEE7,#EEF1F6)',
  wallE: 'linear-gradient(90deg,#E6EAF1,#CDD3DE)',
  glassS: 'linear-gradient(180deg,rgba(255,255,255,0.72),rgba(226,232,244,0.55))',
  glassE: 'linear-gradient(90deg,rgba(236,240,248,0.6),rgba(210,218,232,0.5))',
  wood: '#C8AE88',
  woodDark: '#A88F6C',
  floor:
    'repeating-linear-gradient(90deg,rgba(110,80,50,0.10) 0 1px,transparent 1px 24px),repeating-linear-gradient(0deg,rgba(255,255,255,0.35) 0 1px,transparent 1px 96px),linear-gradient(160deg,#F5EEE3,#E6DACA)'
}

/** 桌面光圈、桌签底色（定稿配色） */
export const RING: Record<SceneTable['status'], [string, string]> = {
  FREE: ['#22A06B', 'rgba(34,160,107,0.35)'],
  BUSY: ['#3F51D8', 'rgba(63,81,216,0.32)'],
  HELD: ['#E6A54A', 'rgba(230,165,74,0.35)'],
  OFF: ['#9AA3B2', 'rgba(154,163,178,0.35)']
}
const CHIP_BG: Record<SceneTable['status'], string> = { FREE: '#16794C', BUSY: '#3F51D8', HELD: '#B45309', OFF: '#5B6474' }
const CHIP_TEXT: Record<SceneTable['status'], string> = { FREE: '空闲', BUSY: '使用中', HELD: '已预留', OFF: '停用' }

/** 桌签文字：大桌写全；小桌和圆桌在用时只写桌号（蓝色桌签本身就表示在用） */
export const chipText = (status: SceneTable['status'], small: boolean) => (small && status === 'BUSY' ? '' : CHIP_TEXT[status])

const px = (n: number) => `${Math.round(n * 10) / 10}px`
const CARPETS = ['#E9E5F3', '#E3EEE8', '#F2E8DC']
/** 桌游盒配色：盒身 + 书名条 */
const BOXES: [string, string][] = [
  ['#2F3E9E', '#F3D27A'],
  ['#B8432F', '#FBE7C6'],
  ['#D9962A', '#3A2A1A'],
  ['#2F7D58', '#F4EBD0'],
  ['#232A36', '#E8C468'],
  ['#EFE7D6', '#B8432F'],
  ['#6A4BB8', '#FFFFFF'],
  ['#226E9E', '#FFE08A'],
  ['#A83A5C', '#FFFFFF'],
  ['#4E5B2E', '#F1E3B5']
]
/** 固定的伪随机：同一张图每次画出来一样 */
const rnd = (i: number) => {
  const x = Math.sin(i * 12.9898) * 43758.5453
  return x - Math.floor(x)
}

/**
 * 让浮动标签始终正对镜头。水平转角走 CSS 变量 --m3-bz（房间上设置，等于 −转角），
 * 拖动旋转时只改房间的变量和变换，面片不用重算。
 */
export const billboard = (z: number, tilt: boolean) =>
  tilt ? `translateZ(${z}px) rotateZ(var(--m3-bz, ${-RZ}deg)) rotateX(${-RX}deg)` : `translateZ(${FLAT_CHIP_Z}px)`

/** 平面图的标签一律压在最上层（高过墙顶），不被墙、前台挡住；透视带来的位移在 layoutMap 里抵掉 */
export const FLAT_CHIP_Z = 40

export type Side = 'N' | 'S' | 'W' | 'E'
const NORMAL: Record<Side, [number, number]> = { N: [0, -1], S: [0, 1], W: [-1, 0], E: [1, 0] }

/** 一侧的外法线转过 rz 后在屏幕上的方向（y 朝下 = 朝镜头） */
function sideDir(side: Side, rz: number): [number, number] {
  const a = (rz * Math.PI) / 180
  const [nx, ny] = NORMAL[side]
  return [nx * Math.cos(a) - ny * Math.sin(a), nx * Math.sin(a) + ny * Math.cos(a)]
}

/** 矮墙所在的半边：以屏幕 13° 方向（默认视角下 S、E 两侧的正中）为中心的半圈 */
const CUT = (13 * Math.PI) / 180

/**
 * 某个水平转角下，各侧的立面看不看得见（朝镜头）、外墙画不画矮。
 * 默认转角时矮墙是 S、E，和定稿一致；转过去以后，转到前面的墙变矮，转到后面的变高，不会挡住屋里。
 */
export function sideView(rz: number): { faces: Record<Side, boolean>; low: Record<Side, boolean> } {
  const faces = {} as Record<Side, boolean>
  const low = {} as Record<Side, boolean>
  for (const k of Object.keys(NORMAL) as Side[]) {
    const [x, y] = sideDir(k, rz)
    faces[k] = y > 1e-6
    low[k] = x * Math.cos(CUT) + y * Math.sin(CUT) > 0
  }
  return { faces, low }
}

interface Ctx {
  pieces: Piece[]
  n: number
  faces: Record<Side, boolean>
}

const add = (ctx: Ctx, p: Omit<Piece, 'key'>) => ctx.pieces.push({ key: `p${ctx.n++}`, ...p })

/** 立方体：朝镜头的立面（南北用 ns 色、东西用 ew 色）和顶面；x、y、w、d 是地面占位，h 是高度 */
function box(ctx: Ctx, x: number, y: number, w: number, d: number, h: number, top: string, ns: string, ew: string) {
  const f = ctx.faces
  if (f.S) add(ctx, { style: { left: px(x), top: px(y + d - h), width: px(w), height: px(h), transformOrigin: '50% 100%', transform: 'rotateX(-90deg)', background: ns } })
  if (f.N) add(ctx, { style: { left: px(x), top: px(y - h), width: px(w), height: px(h), transformOrigin: '50% 100%', transform: 'rotateX(-90deg)', background: ns } })
  if (f.E) add(ctx, { style: { left: px(x + w - h), top: px(y), width: px(h), height: px(d), transformOrigin: '100% 50%', transform: 'rotateY(90deg)', background: ew } })
  if (f.W) add(ctx, { style: { left: px(x), top: px(y), width: px(h), height: px(d), transformOrigin: '0 50%', transform: 'rotateY(-90deg)', background: ew } })
  add(ctx, { style: { left: px(x), top: px(y), width: px(w), height: px(d), transform: `translateZ(${h}px)`, background: top, borderRadius: '2px' } })
}

/** 桌游墙正面：3 层格子，每格平放一摞盒子（偶尔竖放一排或空一格）。返回面片里的小块 */
function shelfFace(len: number, high: number, seed: number, along: 'x' | 'y'): Style[] {
  const kids: Style[] = []
  const rows = 3
  const cols = Math.max(1, Math.round(len / 16))
  const f = 2
  const rh = (high - f * (rows + 1)) / rows
  const cw = (len - f * (cols + 1)) / cols
  // 正面平面里：u = 离地高度，v = 沿墙方向。竖立面（rotateY）里 u 是 left、v 是 top；横立面（rotateX）里 u 从底往上
  const put = (u: number, v: number, uh: number, vl: number, bg: string) =>
    kids.push(
      along === 'y'
        ? { left: px(u), top: px(v), width: px(uh), height: px(vl), background: bg }
        : { left: px(v), top: px(high - u - uh), width: px(vl), height: px(uh), background: bg }
    )
  let gi = seed * 97
  for (let r = 0; r < rows; r++)
    for (let c = 0; c < cols; c++) {
      const u0 = f + r * (rh + f)
      const v0 = f + c * (cw + f)
      put(u0, v0, rh, cw, 'linear-gradient(90deg,#B89C78,#CDB48F)')
      const kind = rnd(seed * 31 + r * 7 + c * 13)
      if (kind < 0.1) continue
      if (kind < 0.3) {
        // 竖放一排，书脊朝外
        for (let v = v0 + 1; v + 3 < v0 + cw; v += 3.4) {
          const [body] = BOXES[Math.floor(rnd(gi++) * BOXES.length)]
          put(u0, v, rh - 1 - Math.floor(rnd(gi) * 2), 3, body)
        }
        continue
      }
      // 平放一摞：大盒在下、小盒在上，中间一条书名条
      let h = 0
      const n = 2 + Math.floor(rnd(seed + r * 5 + c) * 2)
      for (let j = 0; j < n && h < rh - 2; j++) {
        const th = Math.min(2.6 + rnd(gi) * 1.2, rh - h)
        const bw = cw - 1 - j * 1.5
        const [body, title] = BOXES[Math.floor(rnd(gi * 2.3 + 4) * BOXES.length)]
        put(u0 + h, v0 + (cw - bw) / 2, th, bw, `linear-gradient(${along === 'y' ? '90deg' : '0deg'},transparent 40%,${title} 40% 60%,transparent 60%) 50% 50% / 100% 100%,${body}`)
        h += th + 0.3
        gi++
      }
    }
  return kids
}

/**
 * 椅子上的匿名棋子（S14h，只表示人数）：定稿里的桌游棋子——圆锥身子 + 圆球头，上下同色（珊瑚红，和蓝色座位、
 * 状态色都分得开）。立体图里正对镜头；平面图里从上往下看是圆底 + 中间的球头。
 */
function person(ctx: Ctx, x: number, y: number, tilt: boolean) {
  if (tilt)
    add(ctx, {
      style: { left: px(x - 6), top: px(y - 18), width: '12px', height: '18px', transformOrigin: '50% 100%', transform: billboard(6, true), pointerEvents: 'none' },
      kids: [
        { left: '0', top: '6px', width: '12px', height: '12px', clipPath: 'polygon(50% 0, 100% 100%, 0 100%)', background: `linear-gradient(90deg,${PAWN[2]},${PAWN[1]} 45%,${PAWN[0]} 70%,${PAWN[2]})`, borderRadius: '0' },
        { left: '2.5px', top: '0', width: '7px', height: '7px', borderRadius: '50%', background: `radial-gradient(circle at 35% 35%,${PAWN[1]},${PAWN[0]} 55%,${PAWN[2]})` }
      ]
    })
  else
    add(ctx, {
      style: { left: px(x - 5.5), top: px(y - 5.5), width: '11px', height: '11px', transform: 'translateZ(7px)', pointerEvents: 'none' },
      kids: [
        { left: '0', top: '0', width: '11px', height: '11px', borderRadius: '50%', background: `radial-gradient(circle,${PAWN[0]} 55%,${PAWN[2]})` },
        { left: '2.5px', top: '2.5px', width: '6px', height: '6px', borderRadius: '50%', background: `radial-gradient(circle at 35% 35%,${PAWN[1]},${PAWN[0]} 70%)`, boxShadow: '0 0.5px 1.5px rgba(0,0,0,0.35)' }
      ]
    })
}

function table(ctx: Ctx, e: MapElement, cell: number, t: SceneTable, tilt: boolean, chips: boolean, picked?: string) {
  const x = e.x * cell
  const y = e.y * cell
  const w = e.w * cell
  const d = e.h * cell
  const round = e.shape === 'ROUND'
  const r = round ? '50%' : '6px'
  const cx = x + w / 2
  const cy = y + d / 2
  // 地面阴影
  add(ctx, { style: { left: px(x + 3), top: px(y + 4), width: px(w), height: px(d), borderRadius: r, background: 'rgba(40,30,20,0.18)', filter: 'blur(3px)' } })
  if (tilt) add(ctx, { style: { left: px(cx - 2), top: px(cy), width: '4px', height: px(TABLE_Z), transformOrigin: '50% 0', transform: 'rotateX(-90deg)', background: '#7A8394' } })
  // 椅子：圆桌一圈；方桌先上下再左右，长桌多放在长边
  const n = Math.max(1, t.capacity)
  const seats: { x: number; y: number; side: string }[] = []
  if (round) {
    for (let i = 0; i < n; i++) {
      const a = (Math.PI * 2 * i) / n + Math.PI
      seats.push({ x: cx + Math.cos(a) * (w / 2 + CHAIR_GAP), y: cy + Math.sin(a) * (d / 2 + CHAIR_GAP), side: 'r' })
    }
  } else {
    const long = w >= d * 1.5 ? 'x' : d >= w * 1.5 ? 'y' : ''
    const order = long === 'x' ? ['N', 'S', 'N', 'S', 'N', 'S', 'W', 'E'] : long === 'y' ? ['W', 'E', 'W', 'E', 'W', 'E', 'N', 'S'] : ['N', 'S', 'W', 'E']
    const per: Record<string, number> = {}
    const slots: string[] = []
    for (let i = 0; i < n; i++) {
      const s = order[i % order.length]
      per[s] = (per[s] ?? 0) + 1
      slots.push(s)
    }
    const seen: Record<string, number> = {}
    for (const s of slots) {
      const j = (seen[s] = (seen[s] ?? 0) + 1) - 1
      const m = per[s]
      if (s === 'N' || s === 'S') seats.push({ x: x + (w / m) * (j + 0.5), y: s === 'N' ? y - CHAIR_GAP : y + d + CHAIR_GAP, side: s })
      else seats.push({ x: s === 'W' ? x - CHAIR_GAP : x + w + CHAIR_GAP, y: y + (d / m) * (j + 0.5), side: s })
    }
  }
  const half = CHAIR / 2
  const back = 9
  const seated = Math.min(t.people ?? 0, seats.length)
  seats.forEach((s, i) => {
    const sat = i < seated
    add(ctx, { style: { left: px(s.x - half), top: px(s.y - half), width: px(CHAIR), height: px(CHAIR), borderRadius: s.side === 'r' ? '50%' : '3px', transform: 'translateZ(6px)', background: sat ? SEAT_ON : '#D3D8E1', boxShadow: '0 0 0 1px rgba(17,24,39,0.08)' } })
    if (sat) person(ctx, s.x, s.y, tilt)
    if (!tilt || s.side === 'r') return
    const bg = sat ? '#8E9BE8' : '#BCC3CF'
    if (s.side === 'N' || s.side === 'S') {
      const by = s.side === 'N' ? s.y - half - back : s.y + half - back
      add(ctx, { style: { left: px(s.x - half), top: px(by), width: px(CHAIR), height: px(back), transformOrigin: '50% 100%', transform: 'translateZ(6px) rotateX(-90deg)', background: bg, borderRadius: '2px 2px 0 0' } })
    } else {
      const bx = s.side === 'W' ? s.x - half - back : s.x + half - back
      add(ctx, { style: { left: px(bx), top: px(s.y - half), width: px(back), height: px(CHAIR), transformOrigin: '100% 50%', transform: 'translateZ(6px) rotateY(90deg)', background: bg, borderRadius: '2px 0 0 2px' } })
    }
  })
  // 桌面厚度 + 桌面（统一原色，点它看桌位卡）
  for (const z of [TABLE_Z - 4, TABLE_Z - 2]) add(ctx, { style: { left: px(x), top: px(y), width: px(w), height: px(d), borderRadius: r, transform: `translateZ(${z}px)`, background: '#C9D0DC' } })
  add(ctx, { table: t.id, style: { left: px(x), top: px(y), width: px(w), height: px(d), borderRadius: r, transform: `translateZ(${TABLE_Z}px)`, background: 'linear-gradient(160deg,#FFFFFF,#E9EDF4)' } })
  // 状态光圈：和桌面同形，只描边加向内柔光；选中时加粗
  const [ring, glow] = RING[t.status]
  const on = picked === t.id
  const o = 2
  add(ctx, {
    style: {
      left: px(x - o),
      top: px(y - o),
      width: px(w + o * 2),
      height: px(d + o * 2),
      boxSizing: 'border-box',
      borderRadius: round ? '50%' : `${6 + o}px`,
      transform: `translateZ(${TABLE_Z + 0.5}px)`,
      border: `${on ? 3 : 2}px ${t.status === 'OFF' ? 'dashed' : 'solid'} ${ring}`,
      boxShadow: `inset 0 0 ${on ? 10 : 6}px ${glow}`,
      pointerEvents: 'none'
    }
  })
  if (chips && !tilt) {
    // 平面图：桌号直接写在桌面正中，颜色就是状态色，字号随桌面大小（S14h-AC-13）
    const size = Math.max(8, Math.min(18, w * 0.4, d * 0.55))
    add(ctx, { chip: { code: t.short_code, text: '', bg: '', size, num: { color: ring } }, style: { left: px(x), top: px(y), width: px(w), height: px(d), transform: billboard(0, false) } })
  } else if (chips)
    add(ctx, {
      chip: { code: t.short_code, text: chipText(t.status, round || Math.min(w, d) < 4 * cell || w * d < 30 * cell * cell), bg: CHIP_BG[t.status] },
      style: { left: px(cx - 50), top: px(tilt ? cy - 26 : cy - 13), width: '100px', height: '26px', transformOrigin: '50% 100%', transform: billboard(tilt ? TABLE_Z + 16 : TABLE_Z + 2, tilt) }
    })
}

/** 外墙在哪一侧：横墙看上下边，竖墙看左右边；不贴边的是室内隔墙 */
export function wallSide(e: MapElement, cols: number, rows: number): Side | '' {
  if (e.w >= e.h) return e.y === 0 ? 'N' : e.y + e.h >= rows ? 'S' : ''
  return e.x === 0 ? 'W' : e.x + e.w >= cols ? 'E' : ''
}

/** 顺时针转 90°：横向的店在窄屏上竖过来画，更大更清楚 */
export function turnUpright<T extends MapElement>(elements: T[], rows: number): T[] {
  return elements.map((e) => ({ ...e, x: rows - e.y - e.h, y: e.x, w: e.h, h: e.w }))
}

export interface SceneOptions {
  cell: number
  cols: number
  rows: number
  tilt: boolean
  /** 叠放的全店视图里不画桌签，只画楼层签 */
  chips: boolean
  /** 这是不是最底层（楼梯在底层画台阶，楼上画楼梯口） */
  ground: boolean
  picked?: string
  /** 水平转角（度），默认 RZ；只决定画哪些立面、哪面墙矮 */
  rz?: number
}

/** 一层的面片；elements 是这一层按绘制顺序排好的元素（floorMap.floorElements） */
export function floorScene(elements: MapElement[], tables: SceneTable[], o: SceneOptions): Piece[] {
  const view = sideView(o.rz ?? RZ)
  const ctx: Ctx = { pieces: [], n: 0, faces: view.faces }
  const { cell, cols, rows, tilt } = o
  const W = cols * cell
  const H = rows * cell
  const byId = new Map(tables.map((t) => [t.id, t]))
  // 楼板：两层木色厚度 + 木地板
  for (const [z, bg] of [
    [-5, C.woodDark],
    [-3, C.wood],
    [-1.5, C.wood]
  ] as const)
    add(ctx, { style: { left: '0', top: '0', width: px(W), height: px(H), borderRadius: '6px', transform: `translateZ(${z}px)`, background: bg } })
  add(ctx, { style: { left: '0', top: '0', width: px(W), height: px(H), borderRadius: '6px', backgroundColor: '#EFE6D8', backgroundImage: C.floor } })

  let room = 0
  let plant = 0
  let shelf = 0
  for (const e of elements) {
    const x = e.x * cell
    const y = e.y * cell
    const w = e.w * cell
    const d = e.h * cell
    switch (e.kind) {
      case 'ROOM': {
        add(ctx, { style: { left: px(x + 2), top: px(y + 2), width: px(w - 4), height: px(d - 4), transform: 'translateZ(0.3px)', background: CARPETS[room++ % CARPETS.length], borderRadius: '3px', boxShadow: 'inset 0 0 0 1px rgba(17,24,39,0.06)' } })
        if (e.label) add(ctx, { chip: { code: '', text: e.label, bg: '' }, style: { left: px(x + 6), top: px(y + 5), transform: 'translateZ(0.6px)' } })
        break
      }
      case 'LABEL':
        if (e.label) add(ctx, { chip: { code: '', text: e.label, bg: '' }, style: { left: px(x), top: px(y), width: px(w), height: px(d), transform: 'translateZ(0.6px)' } })
        break
      case 'DOOR':
        add(ctx, { style: { left: px(x), top: px(y), width: px(w), height: px(d), transform: 'translateZ(0.3px)', background: '#D9C2A0', borderRadius: '2px' } })
        break
      case 'WALL': {
        const side = wallSide(e, cols, rows)
        if (side && view.low[side]) box(ctx, x, y, w, d, CURB_H, C.wallTop, C.wallS, C.wallE)
        else if (side) box(ctx, x, y, w, d, WALL_H, C.wallTop, C.wallS, C.wallE)
        else box(ctx, x, y, w, d, GLASS_H, C.wood, C.glassS, C.glassE)
        break
      }
      case 'WINDOW': {
        // 只画在高墙上：贴在墙的内侧面
        const hw = 14
        const lift = 9
        const side = wallSide(e, cols, rows)
        if (!side || view.low[side]) break
        if (side === 'S')
          add(ctx, { style: { left: px(x), top: px(y - hw - lift), width: px(w), height: px(hw), transformOrigin: `50% ${hw + lift}px`, transform: 'rotateX(-90deg) translateZ(-0.6px)', background: 'linear-gradient(180deg,#BFD8F5,#E3EEFB)', border: '2px solid #FFFFFF', boxSizing: 'border-box', borderRadius: '2px' } })
        else if (side === 'E')
          add(ctx, { style: { left: px(x - hw - lift), top: px(y), width: px(hw), height: px(d), transformOrigin: `${hw + lift}px 50%`, transform: 'rotateY(90deg) translateZ(0.6px)', background: 'linear-gradient(90deg,#BFD8F5,#E3EEFB)', border: '2px solid #FFFFFF', boxSizing: 'border-box', borderRadius: '2px' } })
        else if (side === 'N')
          add(ctx, { style: { left: px(x), top: px(y + d - hw - lift), width: px(w), height: px(hw), transformOrigin: `50% ${hw + lift}px`, transform: 'rotateX(-90deg) translateZ(0.6px)', background: 'linear-gradient(180deg,#BFD8F5,#E3EEFB)', border: '2px solid #FFFFFF', boxSizing: 'border-box', borderRadius: '2px' } })
        else if (side === 'W')
          add(ctx, { style: { left: px(x + w - hw - lift), top: px(y), width: px(hw), height: px(d), transformOrigin: `${hw + lift}px 50%`, transform: 'rotateY(90deg) translateZ(-0.6px)', background: 'linear-gradient(90deg,#BFD8F5,#E3EEFB)', border: '2px solid #FFFFFF', boxSizing: 'border-box', borderRadius: '2px' } })
        break
      }
      case 'SHELF': {
        // 白橡木格子柜；正面朝长边两侧
        const faceColor = '#D9C2A0'
        box(ctx, x, y, w, d, SHELF_H, '#E8D7BC', '#CDB48F', '#CDB48F')
        const s = shelf++
        if (d >= w) {
          add(ctx, { kids: shelfFace(d, SHELF_H, s, 'y'), style: { left: px(x), top: px(y), width: px(SHELF_H), height: px(d), transformOrigin: '0 50%', transform: 'translateZ(0.5px) rotateY(-90deg)', background: faceColor } })
          add(ctx, { kids: shelfFace(d, SHELF_H, s + 50, 'y'), style: { left: px(x + w - SHELF_H), top: px(y), width: px(SHELF_H), height: px(d), transformOrigin: '100% 50%', transform: 'rotateY(90deg) translateZ(0.5px) scaleX(-1)', background: faceColor } })
        } else {
          add(ctx, { kids: shelfFace(w, SHELF_H, s, 'x'), style: { left: px(x), top: px(y + d - SHELF_H), width: px(w), height: px(SHELF_H), transformOrigin: '50% 100%', transform: 'rotateX(-90deg) translateZ(0.5px)', background: faceColor } })
          add(ctx, { kids: shelfFace(w, SHELF_H, s + 50, 'x'), style: { left: px(x), top: px(y - SHELF_H), width: px(w), height: px(SHELF_H), transformOrigin: '50% 100%', transform: 'rotateX(-90deg) translateZ(-0.5px) scaleX(-1)', background: faceColor } })
        }
        break
      }
      case 'DESK':
        box(ctx, x, y, w, d, DESK_H, '#3A4252', '#262C38', '#2E3542')
        if (e.label && o.chips) add(ctx, { chip: { code: '', text: e.label, bg: '#2A3140', size: 9 }, style: { left: px(x + w / 2 - 50), top: px(tilt ? y + d / 2 - 26 : y + d / 2 - 13), width: '100px', height: '26px', transformOrigin: '50% 100%', transform: billboard(DESK_H + 10, tilt) } })
        break
      case 'STAIRS': {
        const along = d >= w
        const len = along ? d : w
        const steps = Math.max(3, Math.round(len / 6))
        const sl = len / steps
        if (o.ground) {
          for (let i = 0; i < steps; i++) {
            const top = '#EFE2CB'
            const side = i % 2 ? '#D9C2A0' : '#D2B996'
            if (along) box(ctx, x, y + d - (i + 1) * sl, w, sl, 4 * (i + 1), top, side, '#C8AE88')
            else box(ctx, x + w - (i + 1) * sl, y, sl, d, 4 * (i + 1), top, side, '#C8AE88')
          }
        } else {
          add(ctx, { style: { left: px(x), top: px(y), width: px(w), height: px(d), transform: 'translateZ(0.3px)', background: `repeating-linear-gradient(${along ? '0deg' : '90deg'},#4A5160 0 5px,#3A404C 5px 8px)`, boxShadow: 'inset 0 5px 8px rgba(0,0,0,0.45)', borderRadius: '2px' } })
          box(ctx, x - 2, y - 2, w + 4, 2, 12, C.wood, C.glassS, C.glassE)
          box(ctx, x - 2, y - 2, 2, d + 4, 12, C.wood, C.glassS, C.glassE)
        }
        if (e.label && o.chips) {
          const z = o.ground ? 4 * steps + 8 : 16
          add(ctx, { chip: { code: o.ground ? '↑' : '↓', text: e.label, bg: '#2A3140', size: 9 }, style: { left: px(x + w / 2 - 50), top: px(tilt ? y + d / 2 - 26 : y + d / 2 - 13), width: '100px', height: '26px', transformOrigin: '50% 100%', transform: billboard(tilt ? z : 2, tilt) } })
        }
        break
      }
      case 'PLANT': {
        const s = Math.min(w, d) * 0.7
        const px0 = x + (w - s) / 2
        const py0 = y + (d - s) / 2
        box(ctx, px0, py0, s, s, 9, '#5B4332', '#D8C0A0', '#C5AB88')
        const cx = px0 + s / 2
        const cy = py0 + s / 2
        const leaf = (rot: number, left: number, lw: number, lh: number, col: string): Style => ({ left: px(left), bottom: '0', width: px(lw), height: px(lh), borderRadius: '50% 50% 50% 50% / 70% 70% 30% 30%', transformOrigin: '50% 100%', transform: `rotate(${rot}deg)`, background: `linear-gradient(180deg,${col},#2F7D52)` })
        if (tilt) {
          for (const a of [0, 60, 120])
            add(ctx, {
              style: { left: px(cx - 12), top: px(cy - 24), width: '24px', height: '24px', transformOrigin: '50% 100%', transform: `translateZ(9px) rotateZ(${a + plant * 20}deg) rotateX(-90deg)` },
              kids: [leaf(-28, 4, 7, 18, '#7CC79A'), leaf(0, 8.5, 7, 22, '#5DB884'), leaf(28, 13, 7, 18, '#7CC79A')]
            })
        } else {
          for (const a of [0, 72, 144, 216, 288])
            add(ctx, { style: { left: px(cx - 3), top: px(cy - 10), width: '6px', height: '10px', borderRadius: '50% 50% 50% 50% / 70% 70% 30% 30%', transformOrigin: '50% 100%', transform: `translateZ(10px) rotate(${a}deg)`, background: 'linear-gradient(180deg,#7CC79A,#2F7D52)' } })
        }
        plant++
        break
      }
      case 'TABLE': {
        const t = e.ref_id ? byId.get(e.ref_id) : undefined
        if (t) table(ctx, e, cell, t, tilt, o.chips, o.picked)
        break
      }
    }
  }
  return ctx.pieces
}

/** 叠放视图里两层之间的高度（按房间进深算，和定稿比例一致） */
export const levelGap = (rows: number, cell: number) => Math.round(rows * cell * 0.55)

/** 透视距离（和样式表里 .m3 的 perspective 一致） */
export const PERSPECTIVE = 1100

export interface FitIn {
  cols: number
  rows: number
  cell: number
  levels: number
  tilt: boolean
  /** 容器可用宽度、可用高度 */
  width: number
  maxH: number
  maxScale: number
  pad?: number
  /** 水平转角（度），默认 RZ */
  rz?: number
}

export interface FitOut {
  scale: number
  dx: number
  dy: number
  /** 叠放时两层之间的高度（未缩放）：尽量把可用高度撑满，让各层均匀分布 */
  gap: number
}

/** 叠放时层间高度的范围（占房间进深的比例） */
const GAP_MIN = 0.45
const GAP_MAX = 1.3

/**
 * 按真实的变换算整张图投到屏幕上的外接框（含透视），反推缩放、层距和居中位移。
 * 每层的变换是 translate(dx, dy − i·抬高) · rotateX · rotateZ · scale3d，以房间中心为基点；
 * 透视原点在容器中心，平移也要过透视（离中心越远，前角放大得越多），所以位移和外接框一起迭代。
 * 缩放先按宽度定；剩下的高度平分给层间距（限 0.45~1.3 倍进深），让各层均匀撑满；放不下最小层距时再缩小。
 */
export function fitScene(o: FitIn): FitOut {
  const pad = o.pad ?? 8
  const W = o.cols * o.cell
  const H = o.rows * o.cell
  const a = ((o.rz ?? RZ) * Math.PI) / 180
  const b = (RX * Math.PI) / 180
  const stacked = o.levels > 1 && o.tilt
  const innerW = o.width - pad * 2
  const innerH = o.maxH - pad * 2
  const zs = o.tilt ? [-6, o.levels > 1 ? 34 : 60] : [0]
  /** 给定缩放、层距、位移，整叠在屏幕上的外接框 */
  const frame = (s: number, gap: number, dx: number, dy: number) => {
    let l = Infinity
    let r = -Infinity
    let t = Infinity
    let btm = -Infinity
    const lift = stacked ? gap * s * Math.sin(b) : 0
    for (let i = 0; i < (stacked ? o.levels : 1); i++)
      for (const x0 of [-W / 2, W / 2])
        for (const y0 of [-H / 2, H / 2])
          for (const z0 of zs) {
            let x = x0 * s
            let y = y0 * s
            let z = z0 * s
            if (o.tilt) {
              ;[x, y] = [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)]
              ;[y, z] = [y * Math.cos(b) - z * Math.sin(b), y * Math.sin(b) + z * Math.cos(b)]
            }
            const k = PERSPECTIVE / (PERSPECTIVE - z)
            const X = (x + dx) * k
            const Y = (y + dy - i * lift) * k
            l = Math.min(l, X)
            r = Math.max(r, X)
            t = Math.min(t, Y)
            btm = Math.max(btm, Y)
          }
    return { l, r, t, b: btm }
  }
  /** 给定缩放和层距，把整叠挪到容器正中 */
  const center = (s: number, gap: number) => {
    let dx = 0
    let dy = 0
    for (let i = 0; i < 5; i++) {
      const q = frame(s, gap, dx, dy)
      dx -= (q.l + q.r) / 2
      dy -= (q.t + q.b) / 2
    }
    return { dx, dy, q: frame(s, gap, dx, dy) }
  }
  /** 给定层距，放得进宽和高的最大缩放 */
  const fit = (gap: number) => {
    let s = 1
    for (let i = 0; i < 8; i++) {
      const { q } = center(s, gap)
      s = Math.min(o.maxScale, s * Math.min(innerW / (q.r - q.l), innerH / (q.b - q.t)))
    }
    return s
  }
  let gap = levelGap(o.rows, o.cell)
  let s: number
  if (stacked) {
    s = fit(H * GAP_MIN)
    const one = center(s, 0).q
    const up = (o.levels - 1) * Math.sin(b)
    gap = Math.min(H * GAP_MAX, Math.max(H * GAP_MIN, (innerH - (one.b - one.t)) / (up * s)))
    // 透视让层距和高度不严格成比例：再按定下的层距收一次，保证放得进
    s = Math.min(s, fit(gap))
  } else s = fit(0)
  const { dx, dy } = center(s, stacked ? gap : 0)
  return { scale: s, dx, dy, gap }
}

// ---------- 整张图怎么摆（两端组件共用） ----------

/**
 * 楼层签挂在哪：转过 rz 后屏幕上最靠前（最下方）的那个房间角，往屋里收 20px，签尖指在离边 4px 处。
 * 默认视角是西南角，和定稿一致；转图时签跟着换角，不会转到框外。
 */
export function frontCorner(W: number, H: number, rz: number): [number, number] {
  const a = (rz * Math.PI) / 180
  let best: [number, number] = [20, H - 4]
  let far = -Infinity
  for (const [cx, cy, ix, iy] of [
    [0, 0, 1, 1],
    [W, 0, -1, 1],
    [0, H, 1, -1],
    [W, H, -1, -1]
  ]) {
    // 只看旋转后的屏幕 y（俯仰不改前后次序）
    const y = (cx - W / 2) * Math.sin(a) + (cy - H / 2) * Math.cos(a)
    if (y > far + 1e-6) {
      far = y
      best = [cx + ix * 20, cy + iy * 4]
    }
  }
  return best
}

/**
 * 平面图（不倾斜、单层居中）的标签抬到 FLAT_CHIP_Z 后，透视会把它从中心往外推 k 倍（k = 透视 /(透视 − 抬高)）。
 * 反向挪回 (1/k − 1) 倍，让标签仍正压在桌子、前台、楼梯中心。
 */
function flatChips(pieces: Piece[], view: boolean, W: number, H: number, s: number): Piece[] {
  if (view) return pieces
  const back = PERSPECTIVE / (PERSPECTIVE - FLAT_CHIP_Z * s) - 1
  return pieces.map((p) => {
    if (!p.chip?.bg && !p.chip?.num) return p
    // 气泡标签的锚点是框的底部正中（宽 100、高 26）；桌号的锚点是桌面中心
    const ax = parseFloat(p.style.left) + (p.chip.num ? parseFloat(p.style.width) / 2 : 50)
    const ay = parseFloat(p.style.top) + (p.chip.num ? parseFloat(p.style.height) / 2 : 13)
    const k = 1 / (1 + back) - 1
    return { ...p, style: { ...p.style, transform: `translate3d(${(ax - W / 2) * k}px, ${(ay - H / 2) * k}px, ${FLAT_CHIP_Z}px)` } }
  })
}

/** 转角规整到 (−180, 180] */
export const normSpin = (deg: number) => {
  const d = ((deg % 360) + 360) % 360
  return d > 180 ? d - 360 : d
}

/** 拖动旋转：每横向拖动 1 像素转多少度 */
export const SPIN_PER_PX = 0.45
/** 拖过多少像素才算拖动（以内算点按） */
export const DRAG_SLOP = 6

export interface MapInput {
  cols: number
  rows: number
  floors: { code: string; name?: string | null }[]
  elements: MapElement[]
  tables: SceneTable[]
}

export interface MapView {
  /** 'all' 是全店叠放，否则是楼层编号 */
  level: string
  tilt: boolean
  /** 容器宽、高（真实像素） */
  width: number
  height: number
  picked?: string
  /** 一格多少像素，默认 8 */
  cell?: number
  maxScale?: number
  /** 拖动转过的水平角度（度，只对立体和叠放生效），0 是定稿视角 */
  spin?: number
}

export interface MapRoom {
  code: string
  /** 房间（未缩放）的宽高与变换；房间在容器正中，变换以房间中心为基点 */
  width: number
  height: number
  transform: string
  pieces: Piece[]
  /** 浮动标签要反转的角度（CSS 变量 --m3-bz 的值） */
  bz: string
  /** 叠放时的楼层签 */
  tag?: { code: string; text: string; bg: string; style: Style }
}

/**
 * 整张图：横向的店在窄容器（< 520px）里顺时针竖过来；按容器宽高缩放、居中；
 * 叠放时每层是独立的 3D 场景（跨层的前后浏览器会排错），上层在屏幕上抬高，后画的在上面。
 */
export function layoutMap(m: MapInput, v: MapView): MapRoom[] {
  const cell = v.cell ?? 8
  const upright = m.cols > m.rows && v.width < 520
  const elements = upright ? turnUpright(m.elements, m.rows) : m.elements
  const cols = upright ? m.rows : m.cols
  const rows = upright ? m.cols : m.rows
  const all = m.floors.map((f) => f.code)
  const levels = v.level === 'all' ? all : [v.level]
  const stacked = levels.length > 1
  const view = stacked || v.tilt
  const W = cols * cell
  const H = rows * cell
  const rz = RZ + (view ? normSpin(v.spin ?? 0) : 0)
  const fit = fitScene({ cols, rows, cell, levels: levels.length, tilt: view, width: v.width, maxH: v.height, maxScale: v.maxScale ?? 1.9, rz })
  const lift = fit.gap * fit.scale * Math.sin((RX * Math.PI) / 180)
  const tagAt = frontCorner(W, H, rz)
  return levels.map((code, i) => {
    const mine = floorElements(elements, code)
    const free = mine.filter((e) => e.kind === 'TABLE' && m.tables.find((t) => t.id === e.ref_id)?.status === 'FREE').length
    const name = m.floors.find((f) => f.code === code)?.name
    const bg = i === levels.length - 1 ? '#111827' : '#5B6474'
    return {
      code,
      width: W,
      height: H,
      transform: `translate(${fit.dx}px, ${fit.dy - i * lift}px) ${view ? `rotateX(${RX}deg) rotateZ(${rz}deg) ` : ''}scale3d(${fit.scale}, ${fit.scale}, ${fit.scale})`,
      bz: `${-rz}deg`,
      pieces: flatChips(floorScene(mine, m.tables, { cell, cols, rows, tilt: view, chips: !stacked, ground: all.indexOf(code) === 0, picked: v.picked, rz }), view, W, H, fit.scale),
      tag: stacked
        ? {
            code,
            text: `${name ? `${name} · ` : ''}空 ${free}`,
            bg,
            style: { left: `${tagAt[0] - 50}px`, top: `${tagAt[1] - 30}px`, width: '100px', height: '30px', transformOrigin: '50% 100%', transform: billboard(36, true) }
          }
        : undefined
    }
  })
}

/** 图例：和桌面光圈一样的圆环 */
export const LEGEND: { status: SceneTable['status']; text: string; ring: string; dashed?: boolean }[] = [
  { status: 'FREE', text: '空闲', ring: RING.FREE[0] },
  { status: 'BUSY', text: '使用中', ring: RING.BUSY[0] },
  { status: 'HELD', text: '已预留', ring: RING.HELD[0] },
  { status: 'OFF', text: '停用', ring: RING.OFF[0], dashed: true }
]

/**
 * 拖动旋转的手势判断（两端共用，不碰平台接口）：先动的方向决定这次手势——
 * 横向超过 DRAG_SLOP 就转图，竖向就让给页面滚动；松手时告诉调用方这次是不是拖动（是就别当点按）。
 */
export function spinGesture(get: () => number, set: (deg: number) => void) {
  let x0 = 0
  let y0 = 0
  let base = 0
  let mode: '' | 'spin' | 'scroll' = ''
  return {
    start(x: number, y: number) {
      x0 = x
      y0 = y
      base = get()
      mode = ''
    },
    /** 返回 true 表示这次移动用来转图了（调用方可以拦住默认行为） */
    move(x: number, y: number): boolean {
      const dx = x - x0
      const dy = y - y0
      if (!mode) {
        if (Math.abs(dx) > DRAG_SLOP && Math.abs(dx) > Math.abs(dy)) mode = 'spin'
        else if (Math.abs(dy) > DRAG_SLOP) mode = 'scroll'
      }
      if (mode !== 'spin') return false
      set(normSpin(base + dx * SPIN_PER_PX))
      return true
    },
    /** 返回 true 表示刚才是一次拖动转图 */
    end(): boolean {
      const was = mode === 'spin'
      mode = ''
      return was
    },
    get dragging() {
      return mode === 'spin'
    }
  }
}
