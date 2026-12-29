import { Image, Text, View } from '@tarojs/components'
import { ART_BACK, type LessonScene } from '@boardgame/labels'
import { useMemo, useState } from 'react'
import { layoutBoard, spotAt, THICK } from './sceneLayout'
import type { Art } from './rich'

/** 摆着立体东西的版图斜看的角度；大楼素材按同一个角度渲染，透视才对得上 */
const TILT = 46
/** 很扁的底图（一张板块、一条轨道）再斜就看不清字了，放缓一些 */
const lean = (r: number) => (r > 1.9 ? 28 : TILT)
/** 厚板块侧面用几层叠出来 */
const SIDES = [0, 1, 2, 3]
/** 圆圈浮在棋子上面的高度，和 .lb__ring 的 translateZ 一致；斜着看时要往下补一点，圈才正好落在原来的位置 */
const RING = 18
/** 画面大小，单位是 750 设计稿的 px */
const W = 620
const H = 440

/** 大图：版图、玩家板或一张牌的特写。镜头可以拉近，棋子立在图上移动，板块有厚度（S31 §4a） */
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
  // 一段里只要有立着或有厚度的东西，从头到尾都斜着看，镜头拉近也不放平；只看牌面和细节时放平
  const solid = pieces.some((p) => p.at.some((a) => a?.solid))
  const tilt = solid ? lean(r) : r > 1.1 && zoom < 1.7 ? 26 : 0
  // 很扁的底图不留一大块空白；同一段里高度不变，画面不会跳
  const high = (q: number) => (Math.min(W, H * q) / q) * (solid ? (q > 1.9 ? 0.94 : 0.86) : 1)
  const tall = Math.min(H, Math.max(...bases.map((b) => high(ratio[b] ?? 1.4))) + 40)
  // 按这一段最大的放大倍数排版，再往小缩：直接放大会糊、有锯齿。里面的尺寸都用 em，跟着一起变。
  // 高度也要一起缩（scale3d），不然远景里棋子会被拉高、版图会变厚
  const top = Math.max(1, ...frames.map((f) => f.board?.look.zoom ?? 1))
  const em = (v: number) => `${v / 10}em`
  return (
    <View className='lb' style={{ height: em(tall) }}>
      <View className='lb__cam' style={{ fontSize: `${top}em`, width: em(w), height: em(h), transform: `rotateX(${tilt}deg) scale3d(${zoom / top}, ${zoom / top}, ${zoom / top}) translate(${50 - x}%, ${50 - y}%)` }}>
        {bases.map((b) =>
          art[b] ? (
            // 必须用 widthFix：H5 的 onLoad 给的是显示尺寸不是原图尺寸，拉伸填满时量到的永远是画框自己的比例，图会一直是扁的
            <Image key={b} className={`lb__base ${b === now.base ? '' : 'lb__base--off'}`} src={art[b]} mode='widthFix' onLoad={(e) => setRatio((v) => ({ ...v, [b]: Number(e.detail.width) / Number(e.detail.height) || 1.4 }))} />
          ) : (
            <View key={b} className={`lb__base lb__base--none ${b === now.base ? '' : 'lb__base--off'}`} />
          )
        )}
        {tilt > 0 && art[now.base] && [1, 2, 3].map((k) => <Image key={`edge${k}`} className='lb__base lb__base--edge' src={art[now.base]} mode='scaleToFill' style={{ transform: `translateZ(${em(-3 * k)})` }} />)}
        {now.rings.map((c, i) => (
          <View key={`${at}:${i}`} className='lb__ring' style={{ left: `${c.x}%`, top: `${c.y}%`, width: em((w * c.size) / 100), height: em((w * c.size) / 100), marginTop: em(RING * Math.tan((tilt * Math.PI) / 180)), animationDelay: `${0.5 + i * 0.35}s` }} />
        ))}
        {pieces.map((p, i) => {
          const { spot, state } = spotAt(p, at)
          const pic = art[spot.item.down ? ART_BACK : spot.item.text]
          const size = (w * spot.w) / 100
          const up = spot.solid === 'up'
          const thick = spot.solid === 'thick' ? size * THICK : 0
          const lift = (w * (spot.lift ?? 0)) / 100 + 1 + (spot.z ?? 0) * 0.3
          const delay = `${Math.min(8, i) * 0.07}s`
          const img = (cls: string, z = 0) => <Image key={`${cls}${z}`} className={`lb__pic ${cls}`} src={pic} mode='widthFix' style={{ width: em(size), ...(z && { transform: `translateZ(${em(z)})` }) }} />
          return (
            <View
              key={p.key}
              className={`lb__piece lb__piece--${state} ${state === 'on' && spot.item.hot ? 'lb__piece--hot' : ''}`}
              style={{ left: `${spot.x}%`, top: `${spot.y}%`, zIndex: 10 + (spot.z ?? 0), transform: `translateZ(${em(lift)})`, transitionDelay: delay }}
            >
              {/* 立着的东西投在版图上的影子 */}
              {up && pic && <View className='lb__cast' style={{ top: em(size * 0.42) }}>{img('')}</View>}
              <View className={`lb__stand ${up ? 'lb__stand--up' : ''}`} style={{ transitionDelay: delay, ...(up && { top: em(size * 0.42), transform: `translate(-50%, -100%) rotateX(${-tilt}deg)` }) }}>
                <View className={`lb__body ${p.moved[at] ? `lb__body--hop${at % 2}` : ''}`}>
                  {thick > 0 && pic && SIDES.map((k) => img(k ? 'lb__pic--side' : 'lb__pic--side lb__pic--foot', (thick * k) / SIDES.length || 0.1))}
                  {pic ? img(up || thick ? 'lb__pic--top' : '', thick) : <Text className='lb__tag' style={{ fontSize: `${2.4 / Math.max(1, zoom * 0.8)}em` }}>{spot.item.text}</Text>}
                  {spot.item.badge && (art[spot.item.badge] ? <Image className='lb__badge' src={art[spot.item.badge]} mode='aspectFit' /> : <Text className='lb__badge lb__badge--text'>{spot.item.badge}</Text>)}
                </View>
              </View>
            </View>
          )
        })}
      </View>
    </View>
  )
}
