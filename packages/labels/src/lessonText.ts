/**
 * 讲解正文的排版（S31）：正文是按行写的文字，小程序和后台用同一套规则显示，写法见 docs/domain/teaching-template.md §4。
 *
 * - `① 名称：说明` 步骤；`· 名称：说明` 要点；`！说明` 提醒；其他是普通段落
 * - `甲｜乙` 表格，第一行是表头
 * - `▦ 甲 甲 ★ 乙` 格子示意图：连着的几行是同一张图；`·` 空格子，`★` 刚放的，`→` `←` 箭头，纯数字是说明，写的字相同颜色就相同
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
export type Block =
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
const GRID = /^▦\s*/
const NAME = /^([^：，。；、\s][^：，。；]{0,11})：(.+)$/

/** 要读的字数：示意图、分行和行首标记不算，和后端 app/rul/layout.py 的 spoken 一致 */
export function lessonLength(text: string): number {
  return Array.from(text.replace(/^\s*▦.*$/gm, '').replace(/^\s*(?:[①-⑳·]|！)\s*|\n|｜/gm, '')).length
}

function line(s: string): Line {
  const m = NAME.exec(s)
  return m ? { name: m[1], text: m[2] } : { text: s }
}

export function lessonBlocks(text: string): Block[] {
  const out: Block[] = []
  const tones: string[] = [] // 几张图共用，同一个字颜色不变
  const last = () => out[out.length - 1]
  for (const raw of text.split('\n')) {
    const s = raw.trim()
    if (!s) continue
    const prev = last()
    if (GRID.test(s)) {
      const row = s.replace(GRID, '').split(/\s+/).filter(Boolean).map((c): Cell => {
        if (c === '·') return { text: '', tone: 'empty' }
        if (c === '★') return { text: c, tone: 'new' }
        if (c === '→' || c === '←') return { text: c, tone: 'arrow' }
        if (/^\d+$/.test(c)) return { text: c, tone: 'label' }
        if (!tones.includes(c)) tones.push(c)
        return { text: c, tone: (tones.indexOf(c) % 4) as 0 | 1 | 2 | 3 }
      })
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
