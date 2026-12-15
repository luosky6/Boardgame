import { View } from '@tarojs/components'
import { N_, useT } from '@/i18n'
import './index.scss'

// 定稿 C03Rating：32px 描边星，44px 点击区；选中橙 #E6A54A，未选白底灰边 #C5CBD6
const star = (fill: string, stroke: string) =>
  `url("data:image/svg+xml;charset=utf-8,${encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4-4.7-4.4 6.4-.8z' fill='${fill}' stroke='${stroke}' stroke-width='1.4' stroke-linejoin='round'/></svg>`
  )}")`
const ON = star('#E6A54A', '#E6A54A')
const OFF = star('#FFFFFF', '#C5CBD6')

export const STAR_WORDS = ['', N_('不推荐'), N_('一般'), N_('还行'), N_('好玩'), N_('强烈推荐')]

/** 五颗可点的星（S16 顾客评分）。value 为 0 表示还没打；disabled 时只显示不可点。 */
export default function RateStars({ value, onChange, disabled, size = 'lg' }: { value: number; onChange?: (v: number) => void; disabled?: boolean; size?: 'lg' | 'md' }) {
  const { t } = useT()
  return (
    <View className={`rate-stars rate-stars--${size} ${disabled ? 'rate-stars--off' : ''}`} aria-role='radiogroup' aria-label={t('给这款桌游打分')}>
      {[1, 2, 3, 4, 5].map((n) => (
        <View key={n} className='rate-stars__hit' aria-role='radio' aria-checked={n === value} aria-label={t('{{n}} 星', { n })} onClick={() => !disabled && onChange?.(n)}>
          <View className='rate-stars__star' style={{ backgroundImage: n <= value ? ON : OFF }} />
        </View>
      ))}
    </View>
  )
}
