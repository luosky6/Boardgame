/**
 * 讲解正文的排版（S31）：正文是按行写的文字，小程序和后台用同一套规则显示，写法见 docs/domain/teaching-template.md §4。
 *
 * - `① 名称：说明` 步骤；`· 名称：说明` 要点；`！说明` 提醒；其他是普通段落
 * - `甲｜乙` 表格，第一行是表头
 * - `▦ 甲 甲 ★ 乙` 格子示意图：连着的几行是同一张图；`·` 空格子，`★` 刚放的，`→` `←` 箭头，纯数字是说明，写的字相同颜色就相同
 * - `▶ 牌 8 [9]｜17点｜说明` 动画的一个画面：连着的几行是同一段动画
 * - `▶ 图 版图 战士@30,40 ◎@30,40 ⌕@30,40,2｜结果｜说明` 一张大图：东西放在百分比坐标上，◎ 画圈，⌕ 把镜头拉近
 * - 大图上的大小后面加 `^`（`战士@30,40,8^`）表示立着：棋子、大楼、骰子；加 `_` 表示有厚度的板块；都不加是平放的薄片
 * - 句子里的 `{锁}` 是小图标
 */
export interface Line {
  /** 开头的名称，加粗显示 */
  name?: string
  text: string
}
export interface Cell {
  text: string
  /** empty 空格子、new 刚放的、arrow 箭头、label 只有数字的说明格，其余 0~3 是颜色 */
  tone: 'empty' | 'new' | 'arrow' | 'label' | 0 | 1 | 2 | 3
}
/** 动画里的一项：text 也是图片素材的名称 */
export interface SceneItem extends Cell {
  /** 背面朝上的牌 */
  down?: boolean
  /** 突出显示 */
  hot?: boolean
  /** 放在上面的标记 */
  badge?: string
  /** 整张桌面上每件东西的样子：牌、骰子或配件 */
  as?: 'card' | 'dice' | 'item'
}
/** 桌面上的一个区域，例如牌库、弃牌堆、某位玩家面前 */
export interface Zone {
  name: string
  items: SceneItem[]
}
/** 大图上的一件东西：位置和宽度都是大图的百分比 */
export interface BoardSpot extends SceneItem {
  x: number
  y: number
  size: number
  /** up：立在版图上，x、y 是脚下那一点；thick：有厚度的板块 */
  solid?: 'up' | 'thick'
}
/** 大图：版图、玩家板或一张牌的特写 */
export interface Board {
  /** 底图的素材名 */
  base: string
  spots: BoardSpot[]
  rings: { x: number; y: number; size: number }[]
  /** 镜头对准哪里、放大几倍 */
  look: { x: number; y: number; zoom: number }
}
export interface Scene {
  kind: 'card' | 'grid' | 'dice' | 'track' | 'item' | 'table' | 'board'
  /** 只有大图有 */
  board?: Board
  /** 只有整张桌面有：一行一行的区域 */
  zones?: Zone[][]
  items: SceneItem[]
  /** 这一方退出，整排变淡 */
  out: boolean
  result: string
  caption: string
}
export type Block =
  | { type: 'scene'; frames: Scene[] }
  | { type: 'text'; text: string }
  | { type: 'note'; text: string }
  /** start：第一项是第几步。中间夹了表格或图时，后面的步骤接着编号 */
  | { type: 'steps'; start: number; items: Line[] }
  | { type: 'points'; items: Line[] }
  | { type: 'table'; rows: string[][] }
  | { type: 'grid'; rows: Cell[][] }

const STEP = /^[①-⑳]\s*/
const POINT = /^·\s*/
const NOTE = /^[！!]\s*/
/** 牌背的图片素材名，和后端 rul/layout.py 一致 */
export const ART_BACK = '背面'
const SCENE = /^▶ *(牌|格|骰|轨|物|桌|图) +([^｜]+)｜([^｜]*)｜([^｜]*)$/
const KINDS = { 牌: 'card', 格: 'grid', 骰: 'dice', 轨: 'track', 物: 'item', 桌: 'table', 图: 'board' } as const
const GRID = /^▦\s*/
const NAME = /^([^：，。；、\s][^：，。；]{0,11})：(.+)$/

/** 要读的字数：示意图、分行和行首标记不算，和后端 app/rul/layout.py 的 spoken 一致 */
export function lessonLength(text: string): number {
  return Array.from(text.replace(/^\s*[▦▶].*$/gm, '').replace(/^\s*(?:[①-⑳·]|！)\s*|\n|｜|[{}]/gm, '')).length
}

/** 句子拆成文字和小图标 */
export function lessonParts(text: string): { text: string; icon: boolean }[] {
  return text
    .split(/(\{[^{}\s]{1,12}\})/)
    .filter(Boolean)
    .map((x) => (x.startsWith('{') && x.endsWith('}') ? { text: x.slice(1, -1), icon: true } : { text: x, icon: false }))
}

function line(s: string): Line {
  const m = NAME.exec(s)
  return m ? { name: m[1], text: m[2] } : { text: s }
}

export function lessonBlocks(text: string): Block[] {
  const out: Block[] = []
  const tones: string[] = [] // 几张图共用，同一个字颜色不变
  const last = () => out[out.length - 1]
  const cell = (c: string): Cell => {
    if (c === '·') return { text: '', tone: 'empty' }
    if (c === '★') return { text: c, tone: 'new' }
    if (c === '→' || c === '←') return { text: c, tone: 'arrow' }
    if (/^\d+$/.test(c)) return { text: c, tone: 'label' }
    if (!tones.includes(c)) tones.push(c)
    return { text: c, tone: (tones.indexOf(c) % 4) as 0 | 1 | 2 | 3 }
  }
  const item = (s: string, grid: boolean): SceneItem => {
    const [body, badge] = s.split('@')
    const hot = /^\(.*\)$/.test(body)
    const inner = hot ? body.slice(1, -1) : body
    const down = /^\[.*\]$/.test(inner) // ([9]) 是正在讲的暗牌
    const text = down ? inner.slice(1, -1) : inner
    // 只有格子按名称分颜色
    const base: Cell = grid ? cell(text) : { text, tone: text === '→' ? 'arrow' : 'label' }
    return { ...base, ...(down && { down }), ...(hot && { hot }), ...(badge && { badge }) }
  }
  for (const raw of text.split('\n')) {
    const s = raw.trim()
    if (!s) continue
    const prev = last()
    const scene = SCENE.exec(s)
    if (scene) {
      const kind = KINDS[scene[1] as keyof typeof KINDS]
      const all = scene[2].split(/\s+/).filter(Boolean)
      if (kind === 'table') {
        // 区域写成"名称:东西,东西"，/ 换一行；骰3 是骰子，#宝石 是配件，其他是牌
        const zones: Zone[][] = [[]]
        for (const z of all) {
          if (z === '/') zones.push([])
          if (z === '/' || z === '×') continue
          const [name, list = ''] = z.split(':')
          zones[zones.length - 1].push({
            name,
            items: list.split(',').filter(Boolean).map((raw) => {
              const x = item(raw, false)
              if (/^骰[1-6]$/.test(x.text)) return { ...x, text: x.text.slice(1), as: 'dice' }
              return x.text.startsWith('#') ? { ...x, text: x.text.slice(1), as: 'item' } : { ...x, as: 'card' }
            })
          })
        }
        const frame: Scene = { kind, zones, items: zones.flat().flatMap((z) => z.items), out: all.includes('×'), result: scene[3].trim(), caption: scene[4].trim() }
        if (prev?.type === 'scene') prev.frames.push(frame)
        else out.push({ type: 'scene', frames: [frame] })
        continue
      }
      if (kind === 'board') {
        const board: Board = { base: all[0], spots: [], rings: [], look: { x: 50, y: 50, zoom: 1 } }
        for (const raw of all.slice(1)) {
          const cut = raw.lastIndexOf('@')
          const solid = raw.endsWith('^') ? 'up' : raw.endsWith('_') ? 'thick' : undefined
          const [x, y, third] = raw.slice(cut + 1, solid && -1).split(',').map(Number)
          if (cut < 1 || Number.isNaN(x + y)) continue
          const body = raw.slice(0, cut)
          if (body === '⌕') board.look = { x, y, zoom: third || 1 }
          else if (body === '◎') board.rings.push({ x, y, size: third || 14 })
          else board.spots.push({ ...item(body, false), x, y, size: third || 12, ...(solid && { solid }) })
        }
        const frame: Scene = { kind, board, items: board.spots, out: false, result: scene[3].trim(), caption: scene[4].trim() }
        if (prev?.type === 'scene') prev.frames.push(frame)
        else out.push({ type: 'scene', frames: [frame] })
        continue
      }
      const items = all.filter((x) => x !== '×').map((x) => item(x, kind === 'grid'))
      const frame: Scene = { kind, items, out: all.includes('×'), result: scene[3].trim(), caption: scene[4].trim() }
      if (prev?.type === 'scene') prev.frames.push(frame)
      else out.push({ type: 'scene', frames: [frame] })
    } else if (GRID.test(s)) {
      const row = s.replace(GRID, '').split(/\s+/).filter(Boolean).map((c) => cell(c))
      if (prev?.type === 'grid') prev.rows.push(row)
      else out.push({ type: 'grid', rows: [row] })
    } else if (STEP.test(s)) {
      const x = line(s.replace(STEP, ''))
      // 又从①开始就是另一组步骤
      if (prev?.type === 'steps' && !s.startsWith('①')) prev.items.push(x)
      else out.push({ type: 'steps', start: s.charCodeAt(0) - 0x245f, items: [x] })
    } else if (POINT.test(s)) {
      const x = line(s.replace(POINT, ''))
      if (prev?.type === 'points') prev.items.push(x)
      else out.push({ type: 'points', items: [x] })
    } else if (NOTE.test(s)) out.push({ type: 'note', text: s.replace(NOTE, '') })
    else if (s.includes('｜')) {
      const row = s.split('｜').map((c) => c.trim())
      if (prev?.type === 'table') prev.rows.push(row)
      else out.push({ type: 'table', rows: [row] })
    } else out.push({ type: 'text', text: s })
  }
  return out
}
