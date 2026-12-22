import { Card } from 'tdesign-react'
import { useT } from '../i18n'
import type { MenuCode } from '../menu'
import { menuSummary, menuTitle, useMenus } from '../session'

/** S1 占位页：各切片再替换成真实页面 */
export function Placeholder({ code }: { code: MenuCode }) {
  const { t } = useT()
  const item = useMenus().data?.find((m) => m.code === code)
  if (!item) return null
  return (
    <Card title={`${code} ${menuTitle(item)}`}>
      <p>{menuSummary(item)}</p>
      <p style={{ color: 'var(--color-text-secondary)' }}>{t('占位页，内容在后续切片实现。')}</p>
    </Card>
  )
}
