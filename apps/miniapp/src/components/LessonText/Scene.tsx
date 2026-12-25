import { Image, Text, View } from '@tarojs/components'
import { ART_BACK, type LessonScene } from '@boardgame/labels'
import { useEffect, useMemo, useState } from 'react'
import { useT } from '@/i18n'
import Icon from '../Icon'
import { rich, type Art } from './rich'
import { layoutScene, spotAt, units, type Piece as PieceOf, type Spot } from './sceneLayout'

/** 骰子点数 → 九宫格里有点的位置 */
const PIPS: Record<string, number[]> = { 1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8] }
const NINE = [0, 1, 2, 3, 4, 5, 6, 7, 8]
const STEP_MS = 2800

function Badge({ name, art }: { name: string; art: Art }) {
  // 换了标记就重新放一次
  return art[name] ? <Image key={name} className='ls__badge' src={art[name]} mode='aspectFit' /> : <Text key={name} className='ls__badge ls__badge--text'>{name}</Text>
}

/** 没有图的牌只写字：两三个字一行，字多了分两行，都要放得下 */
const fit = (text: string, w: number) => {
  const n = units(text)
  return Math.min(w * 0.42, (w - 18) / Math.max(1, n > 3 ? Math.ceil(n / 2) : n))
}

function Card({ x, art, turning, size }: { x: Spot['item']; art: Art; turning: boolean; size: number }) {
  return (
    <View className={`ls__hop ${turning ? 'ls__hop--on' : ''}`}>
      <View className={`ls__flip ${x.down ? 'ls__flip--down' : ''}`}>
        <View className={`ls__side ${art[x.text] ? 'ls__side--art' : ''}`} style={{ fontSize: `${fit(x.text, size) / 10}em` }}>{art[x.text] ? <Image className='ls__pic' src={art[x.text]} mode='aspectFill' /> : <Text>{x.text}</Text>}</View>
        <View className={`ls__side ls__side--back ${art[ART_BACK] ? 'ls__side--art' : ''}`}>{art[ART_BACK] && <Image className='ls__pic' src={art[ART_BACK]} mode='aspectFill' />}</View>
      </View>
    </View>
  )
}

function Stand({ x, art }: { x: Spot['item']; art: Art }) {
  const pic = art[x.text]
  if (x.tone === 'arrow') return <Text className='ls__arrow'>{x.text}</Text>
  if (!pic) return <Text className='ls__label'>{x.text}</Text>
  return (
    <View className='ls__item'>
      <Image className='ls__item-pic' src={pic} mode='aspectFit' />
      <Text className='ls__item-name'>{x.text}</Text>
    </View>
  )
}

/** 骰子立方体：点数朝上，前面和右面按真骰子的排法 */
const SIDES: Record<string, [number, number]> = { 1: [2, 3], 2: [1, 4], 3: [2, 6], 4: [2, 1], 5: [4, 6], 6: [3, 2] }

function Die({ value, size }: { value: string; size: number }) {
  const [front, right] = SIDES[value]
  const half = `${size / 20}em`
  const turns: [string, number][] = [
    ['', Number(value)],
    ['rotateX(-90deg)', front],
    ['rotateX(90deg)', 7 - front],
    ['rotateY(90deg)', right],
    ['rotateY(-90deg)', 7 - right]
  ]
  return (
    <View className='ls__die' style={{ transform: `translateZ(${half})` }}>
      <View className='ls__die-roll'>
        {turns.map(([turn, v]) => (
          <View key={turn} className={`ls__die-face ${turn ? 'ls__die-face--side' : ''}`} style={{ transform: `${turn} translateZ(${half})` }}>
            {NINE.map((i) => (
              <View key={i} className={PIPS[v].includes(i) ? 'ls__pip' : ''} />
            ))}
          </View>
        ))}
      </View>
    </View>
  )
}

function Face({ kind, x, art, size, turning }: { kind: PieceOf['kind']; x: Spot['item']; art: Art; size: number; turning: boolean }) {
  if (kind === 'zone') return <Text className='ls__zone'>{x.text}</Text>
  if (kind === 'card') return <Card x={x} art={art} turning={turning} size={size} />
  if (kind === 'item') return <Stand x={x} art={art} />
  if (kind === 'marker') return <Text className='ls__marker'>{x.text}</Text>
  if (kind === 'dice' && PIPS[x.text])
    return <Die value={x.text} size={size} />
  return (
    <View className={`ls__cell ${kind === 'grid' ? `lt__cell--${x.tone}` : 'ls__cell--track'} ${x.tone === 'empty' ? 'ls__cell--empty' : ''}`}>
      <Text>{x.text === '·' ? '' : x.text}</Text>
      {kind === 'grid' && x.tone !== 'empty' && <View className={`ls__edge lt__cell--${x.tone}`} />}
    </View>
  )
}

/** 讲解动画（S31 §4a）：一张斜着看的桌面，东西在上面摆放、移动、翻面。玩家点了才播放 */
export default function Scene({ frames, art }: { frames: LessonScene[]; art: Art }) {
  const { t } = useT()
  const [at, setAt] = useState(0)
  const [playing, setPlaying] = useState(false)
  const { pieces, height } = useMemo(() => layoutScene(frames, (name) => !!art[name]), [frames, art])
  // 板块上立着总部、轨道上立着指示物时，上面多留一点
  const tall = pieces.some((p) => p.kind === 'marker' || p.kind === 'dice' || (p.kind === 'grid' && p.at.some((a) => a?.item.badge)))
  const end = frames.length - 1
  const n = Math.min(at, end)
  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(() => (n < end ? setAt(n + 1) : setPlaying(false)), n < end ? STEP_MS : 0)
    return () => clearTimeout(timer)
  }, [playing, n, end])
  const x = frames[n]
  const go = (to: number) => {
    setPlaying(false)
    setAt(Math.max(0, Math.min(end, to)))
  }
  const play = () => {
    if (playing) return setPlaying(false)
    setAt(n === end ? 0 : n + 1) // 点了马上有变化
    setPlaying(true)
  }
  // 1em = 设计稿 10px，两端都能用，不用量屏幕
  const em = (v: number) => `${v / 10}em`
  return (
    <View className='ls'>
      <View className={`ls__view ${tall ? 'ls__view--tall' : ''} ${x.out ? 'ls__view--out' : ''}`}>
        {/* 区域单独一层：和牌放在同一个立体空间里，翻牌时有一半会转到区域下面被盖住 */}
        {[true, false].map((mats) => (
          <View key={String(mats)} className={`ls__table ${mats ? 'ls__table--mats' : ''} ${x.kind === 'table' ? 'ls__table--zones' : ''}`} style={{ height: em(height) }}>
            {pieces.filter((p) => (p.kind === 'zone') === mats).map((p, i) => {
              const { spot, state } = spotAt(p, n)
              const lift = state === 'before' && p.kind !== 'zone' ? -90 : 0
              // 和上一个画面的朝向不同，翻面时先拿起来
              const turning = n > 0 && state === 'on' && spotAt(p, n - 1).spot.item.down !== spot.item.down
              // 讲到哪张牌就把它拿起来放大
              const zoom = state === 'on' && spot.item.hot && p.kind === 'card' ? ' translateZ(1.2em) scale(1.08)' : ''
              return (
                <View
                  key={p.key}
                  className={`ls__piece ls__piece--${p.kind} ls__piece--${state} ${state === 'on' && spot.item.hot ? 'ls__piece--hot' : ''}`}
                  style={{ width: em(spot.w), height: em(spot.h), zIndex: i, transform: `translate(${em(spot.x)}, ${em(spot.y + lift)}) translateZ(${em((spot.z ?? 0) * 0.6)})${zoom}` }}
                >
                  <Face kind={p.kind} x={spot.item} art={art} size={spot.w} turning={turning} />
                  {spot.item.badge && <Badge name={spot.item.badge} art={art} />}
                </View>
              )
            })}
          </View>
        ))}
      </View>
      <View className={`ls__words ${end ? '' : 'ls__words--one'}`}>
        {x.result && (
          <Text key={n} className='ls__result'>
            {rich(x.result, art)}
          </Text>
        )}
        {x.caption && <Text className='ls__caption'>{rich(x.caption, art)}</Text>}
      </View>
      {end > 0 && (
        <View className='ls__bar'>
          <View className={`ls__step ${n === 0 ? 'ls__step--off' : ''}`} ariaRole='button' ariaLabel={t('上一个画面')} onClick={() => go(n - 1)}>
            <Icon name='chev' size={32} className='ls__prev' />
          </View>
          <View className='ls__play' ariaRole='button' ariaLabel={playing ? t('暂停') : n === end ? t('重新播放') : t('播放')} onClick={play}>
            <Icon name={playing ? 'pause' : n === end ? 'replay' : 'play'} size={40} />
          </View>
          <View className={`ls__step ${n === end ? 'ls__step--off' : ''}`} ariaRole='button' ariaLabel={t('下一个画面')} onClick={() => go(n + 1)}>
            <Icon name='chev' size={32} />
          </View>
          <Text className='ls__count'>{`${n + 1}/${frames.length}`}</Text>
        </View>
      )}
    </View>
  )
}
