import { Typography } from 'tdesign-react'
import { useT } from '../i18n'

/** 列表达到一次能取的上限：写明没有显示全（S47） */
export function Truncated({ count, max }: { count: number; max: number }) {
  const { t } = useT()
  if (count < max) return null
  return <Typography.Text theme='warning'>{t('只显示了 {{n}} 条，可能还有没显示的，请用筛选条件缩小范围。', { n: max })}</Typography.Text>
}
