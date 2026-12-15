import { DateRangePicker, MessagePlugin } from 'tdesign-react'
import { clampRange } from '../limits'
import { useT } from '../i18n'

interface Props {
  value: [string, string]
  onChange: (v: [string, string]) => void
  /** 最长天数（来自接口的规则配置）；未读到时不限制，由后端校验 */
  maxDays?: number
}

/** 日期范围选择：超过规则配置的最长天数时把结束日收回，并提示（S23） */
export function LimitedRangePicker({ value, onChange, maxDays }: Props) {
  const { t } = useT()
  return (
    <DateRangePicker
      value={value}
      onChange={(v) => {
        if (v.length !== 2) return
        const { range, clamped } = clampRange([String(v[0]), String(v[1])], maxDays)
        if (clamped) MessagePlugin.warning(t('日期范围最长 {{count}} 天，已自动调整结束日期', { count: maxDays }))
        onChange(range)
      }}
    />
  )
}
