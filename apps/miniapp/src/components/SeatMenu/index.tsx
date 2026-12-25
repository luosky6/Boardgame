import { Text, View } from '@tarojs/components'
import SeatOps, { type OpSeat } from '@/components/SeatOps'
import Sheet from '@/components/Sheet'
import { useT } from '@/i18n'
import './index.scss'

interface Props {
  seats: OpSeat[]
  can: (perm: string) => boolean
  offset: number
  open: boolean
  onOpen: (open: boolean) => void
  /** 浮条文字："已选 2 位 · 跨 T2、T5" */
  text: string
  /** 页面底部有导航栏时，浮条要放高一些 */
  above?: boolean
  onMove?: () => void
  onClear: () => void
  onDone: () => void
}

/**
 * 点玩家后的操作菜单（S-01、S-03 共用）：点一位直接打开，换桌也在菜单里。
 * 要选多位时点"再选几位"，菜单收成底部浮条，接着点其他玩家，再点"操作"。
 */
export default function SeatMenu({ seats, can, offset, open, onOpen, text, above, onMove, onClear, onDone }: Props) {
  const { t } = useT()
  if (!seats.length) return null
  if (!open)
    return (
      <View className={`seat-bar ${above ? 'seat-bar--above' : ''}`}>
        <Text className='seat-bar__text'>{text}</Text>
        <Text className='seat-bar__btn' onClick={() => onOpen(true)}>
          {t('操作')}
        </Text>
        <Text className='seat-bar__close' aria-label={t('取消')} onClick={onClear}>
          ×
        </Text>
      </View>
    )
  return (
    <Sheet open onClose={onClear}>
      <View className='seat-menu'>
        <SeatOps seats={seats} can={can} offset={offset} onDone={onDone} onMove={onMove} onMore={() => onOpen(false)} />
      </View>
    </Sheet>
  )
}
