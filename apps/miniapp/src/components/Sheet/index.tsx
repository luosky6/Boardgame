import { View } from '@tarojs/components'
import type { ReactNode } from 'react'
import './index.scss'

/** 底部弹层外壳（S14c）：半透明遮罩 + 圆角白底，点遮罩关闭。 */
export default function Sheet({ open, onClose, children }: { open: boolean; onClose: () => void; children: ReactNode }) {
  if (!open) return null
  return (
    <View className='sheet'>
      <View className='sheet__mask' onClick={onClose} />
      <View className='sheet__panel'>
        <View className='sheet__grip' />
        {children}
      </View>
    </View>
  )
}
