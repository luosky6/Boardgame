import { Image, Text, View } from '@tarojs/components'
import { ART_BACK, type LessonScene } from '@boardgame/labels'
import { useMemo, useState } from 'react'
import { layoutBoard, spotAt } from './sceneLayout'
import type { Art } from './rich'

/** 画面大小，单位是 750 设计稿的 px */
const W = 620
const H = 440

/** 大图：版图、玩家板或一张牌的特写。镜头可以拉近，棋子在图上移动（S31 §4a） */
export default function Board({ frames, n, art }: { frames: LessonScene[]; n: number; art: Art }) {
  const { pieces, bases } = useMemo(() => layoutBoard(frames), [frames])
  const [ratio, setRatio] = useState<Record<string, number>>({})
  // 换到别的画面时，大图停在最近一次的样子淡出
  const at = frames[n]?.board ? n : Math.max(0, frames.slice(0, n + 1).map((f) => !!f.board).lastIndexOf(true))
  const now = frames[at].board ?? frames.find((f) => f.board)!.board!
  const r = ratio[now.base] ?? 1.4
  const w = Math.min(W, H * r)
  const h = w / r
  const { x, y, zoom } = now.look
  // 很扁的底图不留一大块空白；同一段里高度不变，画面不会跳
  const tall = Math.min(H, Math.max(...bases.map((b) => Math.min(W, H * (ratio[b] ?? 1.4)) / (ratio[b] ?? 1.4))) + 40)
  // 横的大图斜着看，像摆在桌上；拉近看细节和看牌面时放平
  const tilt = r > 1.1 && zoom < 1.7 ? 26 : 0
  const em = (v: number) => `${v / 10}em`
  return (
    <View className='lb' style={{ height: em(tall) }}>
      <View className='lb__cam' style={{ width: em(w), height: em(h), transform: `rotateX(${tilt}deg) scale(${zoom}) translate(${50 - x}%, ${50 - y}%)` }}>
        {bases.map((b) =>
          art[b] ? (
            <Image key={b} className={`lb__base ${b === now.base ? '' : 'lb__base--off'}`} src={art[b]} mode='scaleToFill' onLoad={(e) => setRatio((v) => ({ ...v, [b]: Number(e.detail.width) / Number(e.detail.height) || 1.4 }))} />
          ) : (
            <View key={b} className={`lb__base lb__base--none ${b === now.base ? '' : 'lb__base--off'}`} />
          )
        )}
        {now.rings.map((c, i) => (
          <View key={`${at}:${i}`} className='lb__ring' style={{ left: `${c.x}%`, top: `${c.y}%`, width: em((w * c.size) / 100), height: em((w * c.size) / 100), animationDelay: `${0.5 + i * 0.35}s` }} />
        ))}
        {pieces.map((p, i) => {
          const { spot, state } = spotAt(p, at)
          const pic = art[spot.item.down ? ART_BACK : spot.item.text]
          const size = (w * spot.w) / 100
          return (
            <View
              key={p.key}
              className={`lb__piece lb__piece--${state} ${state === 'on' && spot.item.hot ? 'lb__piece--hot' : ''}`}
              style={{ left: `${spot.x}%`, top: `${spot.y}%`, zIndex: 10 + (spot.z ?? 0), transitionDelay: `${Math.min(8, i) * 0.07}s` }}
            >
              {/* 大小按镜头反过来缩一点，拉近时不会大得挡住版图 */}
              <View className={`lb__stand ${p.moved[at] ? `lb__stand--hop${at % 2}` : ''}`} style={{ transitionDelay: `${Math.min(8, i) * 0.07}s` }}>
                {pic ? <Image className='lb__pic' src={pic} mode='widthFix' style={{ width: em(size) }} /> : <Text className='lb__tag' style={{ fontSize: `${2.4 / Math.max(1, zoom * 0.8)}em` }}>{spot.item.text}</Text>}
                {spot.item.badge && (art[spot.item.badge] ? <Image className='lb__badge' src={art[spot.item.badge]} mode='aspectFit' /> : <Text className='lb__badge lb__badge--text'>{spot.item.badge}</Text>)}
              </View>
            </View>
          )
        })}
      </View>
    </View>
  )
}
