import { Card } from 'tdesign-react'
import type { MenuItem } from '../menu'

/** S1 占位页：各切片再替换成真实页面 */
export function Placeholder({ item }: { item: MenuItem }) {
  return (
    <Card title={`${item.id} ${item.title}`}>
      <p>{item.summary}</p>
      <p style={{ color: 'var(--color-text-secondary)' }}>占位页，内容在后续切片实现。</p>
    </Card>
  )
}
