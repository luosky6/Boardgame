import { Image } from '@tarojs/components'
import { lessonParts } from '@boardgame/labels'

/** 图片素材：名称 → data URL */
export type Art = Record<string, string>

/** 句子里的 {名称} 有素材就显示成小图标，没有就显示文字 */
export const rich = (text: string, art: Art) =>
  lessonParts(text).map((p, i) => (p.icon && art[p.text] ? [<Image key={i} className='lt__icon' src={art[p.text]} mode='aspectFit' />, p.text] : p.text))
