import { Card } from 'tdesign-react'
import { useT } from '../i18n'
import type { MenuItem } from '../menu'

/** S1 占位页：各切片再替换成真实页面 */
export function Placeholder({ item }: { item: MenuItem }) {
  const { t } = useT()
  return (
    <Card title={`${item.id} ${t(item.title)}`}>
      <p>{t(item.summary)}</p>
      <p style={{ color: 'var(--color-text-secondary)' }}>{t('占位页，内容在后续切片实现。')}</p>
    </Card>
  )
}
