import { Image, Text } from '@tarojs/components'
import { useState } from 'react'

interface Props {
  name: string
  url?: string | null
  large?: boolean
}

/**
 * 作品封面（S14g）：有封面图就显示图，没有或加载失败时用作品名首字占位。
 * 样式沿用 app.scss 的 `.cover` / `.cover--lg`。
 */
export default function Cover({ name, url, large }: Props) {
  const [failed, setFailed] = useState(false)
  const cls = `cover ${large ? 'cover--lg' : ''}`
  if (url && !failed) {
    return <Image className={`${cls} cover--img`} src={url} mode='aspectFill' lazyLoad onError={() => setFailed(true)} />
  }
  return <Text className={cls}>{name.slice(0, 1)}</Text>
}
