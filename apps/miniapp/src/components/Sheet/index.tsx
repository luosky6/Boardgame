import { View } from '@tarojs/components'
import type { ReactNode } from 'react'
import './index.scss'

/**
 * 底部弹层外壳（S14c）：半透明遮罩 + 圆角白底，点遮罩关闭。
 * 点桌面板用浅遮罩（能看到下面的地图）；其余弹层用 dim：深遮罩、无把手，和会员码弹层一致。
 */
export default function Sheet({ open, onClose, children, dim = false }: { open: boolean; onClose: () => void; children: ReactNode; dim?: boolean }) {
  if (!open) return null
  return (
    <View className={`sheet${dim ? ' sheet--dim' : ''}`}>
      <View className='sheet__mask' onClick={onClose} />
      <View className='sheet__panel'>
        {!dim && <View className='sheet__grip' />}
        {children}
      </View>
    </View>
  )
}
