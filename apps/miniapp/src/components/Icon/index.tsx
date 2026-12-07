import { View } from '@tarojs/components'
import { layout } from '@/adapters'
import { iconUri, type IconName } from './paths'
import './index.scss'

interface Props {
  name: IconName
  /** 边长（设计稿 px，750 宽） */
  size?: number
  className?: string
}

/**
 * 线性图标（S14a）：SVG 作遮罩、颜色取 currentColor，所以跟随文字颜色和主题变量，不写死颜色。
 */
export default function Icon({ name, size = 44, className = '' }: Props) {
  const uri = iconUri(name)
  return (
    <View
      className={`icon ${className}`}
      style={{ width: layout.px(size), height: layout.px(size), WebkitMaskImage: uri, maskImage: uri }}
    />
  )
}
