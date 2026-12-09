import { View } from '@tarojs/components'
import { medalUri } from '@boardgame/badge-art'
import { layout } from '@/adapters'
import './index.scss'

interface Props {
  icon?: string | null
  kind: string
  /** 已获得的级别，0 = 未获得（置灰） */
  tier: number
  /** 一共几级：1 = 单级徽章（主色），2~3 = 分级徽章（铜、银、金） */
  levels: number
  /** 直径（设计稿 px，750 宽） */
  size?: number
  /** 光泽版：只用于大图（徽章详情），列表一律平涂 */
  sheen?: boolean
}

/**
 * 徽章奖章（S18）：外形、配色、级别装饰都由 @boardgame/badge-art 的 medalSvg 生成，页面不写颜色。
 * 设计规则见 docs/ui/design-system.md「徽章奖章」。
 */
export default function BadgeMedal({ icon, kind, tier, levels, size = 120, sheen = false }: Props) {
  const uri = medalUri({ icon, kind, tier, levels, sheen })
  return <View className='medal' style={{ width: layout.px(size), height: layout.px(size), backgroundImage: uri }} />
}
