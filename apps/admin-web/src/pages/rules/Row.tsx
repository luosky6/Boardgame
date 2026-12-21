import type { ReactNode } from 'react'
import { Typography } from 'tdesign-react'

/** 一行设置：左边名称，右边输入框，说明放在输入框下面（窄窗口不会被挤成一列） */
export function Row({ label, help, children }: { label: string; help?: ReactNode; children: ReactNode }) {
  return (
    <div style={{ display: 'flex', gap: 16 }}>
      <span style={{ flex: '0 0 176px', textAlign: 'right', lineHeight: '32px' }}>{label}</span>
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 4 }}>
        <div style={{ minHeight: 32, display: 'flex', alignItems: 'center' }}>{children}</div>
        {help && <Typography.Text theme='secondary'>{help}</Typography.Text>}
      </div>
    </div>
  )
}
