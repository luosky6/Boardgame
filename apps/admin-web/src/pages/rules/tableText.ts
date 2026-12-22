/** 规则表格的文字写法（S24c）。竖线分隔的表格，模型常看错列；每格带上表头就不容易错 */
const cells = (line: string) => line.split('|').map((x) => x.trim())

/** 有表头和至少一行内容的竖线表格 */
export const hasTable = (text: string) => /^.*\|.*\n.*\|/m.test(text)

/** 每行改写成"表头：值；表头：值"。每张表的第一行是表头；空格子和"-"不写；表格外的文字不变 */
export function spellTable(text: string): string {
  const out: string[] = []
  let head: string[] | undefined
  for (const line of text.split('\n')) {
    if (!line.includes('|')) {
      head = undefined
      out.push(line)
    } else if (!head) {
      head = cells(line)
    } else {
      const names = head
      out.push(
        cells(line)
          .map((v, i) => (v && v !== '-' ? (names[i] ? `${names[i]}：${v}` : v) : ''))
          .filter(Boolean)
          .join('；')
      )
    }
  }
  return out.join('\n')
}
