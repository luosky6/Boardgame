import { View } from '@tarojs/components'
import { artOf, badgeArtUri } from '@boardgame/badge-art'
import { layout } from '@/adapters'
import './index.scss'

interface Props {
  icon?: string | null
  kind: string
  earned: boolean
  /** 圆章直径（设计稿 px，750 宽） */
  size?: number
}

/** 徽章圆章（S18）：素材来自 @boardgame/badge-art；已获得主色描边，未获得置灰。颜色只走主题变量。 */
export default function BadgeMedal({ icon, kind, earned, size = 104 }: Props) {
  const uri = badgeArtUri(artOf(icon, kind))
  return (
    <View className={`medal ${earned ? 'medal--on' : ''}`} style={{ width: layout.px(size), height: layout.px(size) }}>
      <View className='medal__art' style={{ width: layout.px(size * 0.52), height: layout.px(size * 0.52), WebkitMaskImage: uri, maskImage: uri }} />
    </View>
  )
}
