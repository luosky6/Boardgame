import { Image, Text, View } from '@tarojs/components'
import { ART_BACK, type LessonScene } from '@boardgame/labels'
import { useEffect, useMemo, useState } from 'react'
import { useT } from '@/i18n'
import Icon from '../Icon'
import { rich, type Art } from './rich'
import { layoutScene, spotAt, type Piece as PieceOf, type Spot } from './sceneLayout'

/** 骰子点数 → 九宫格里有点的位置 */
const PIPS: Record<string, number[]> = { 1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8] }
const NINE = [0, 1, 2, 3, 4, 5, 6, 7, 8]
const STEP_MS = 2800

function Badge({ name, art }: { name: string; art: Art }) {
  // 换了标记就重新放一次
  return art[name] ? <Image key={name} className='ls__badge' src={art[name]} mode='aspectFit' /> : <Text key={name} className='ls__badge ls__badge--text'>{name}</Text>
}

function Card({ x, art }: { x: Spot['item']; art: Art }) {
  return (
    <View className={`ls__flip ${x.down ? 'ls__flip--down' : ''}`}>
      <View className='ls__side'>{art[x.text] ? <Image className='ls__pic' src={art[x.text]} mode='aspectFill' /> : <Text>{x.text}</Text>}</View>
      <View className='ls__side ls__side--back'>{art[ART_BACK] && <Image className='ls__pic' src={art[ART_BACK]} mode='aspectFill' />}</View>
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

function Face({ kind, x, art }: { kind: PieceOf['kind']; x: Spot['item']; art: Art }) {
  if (kind === 'card') return <Card x={x} art={art} />
  if (kind === 'item') return <Stand x={x} art={art} />
  if (kind === 'marker') return <Text className='ls__marker'>{x.text}</Text>
  if (kind === 'dice' && PIPS[x.text])
    return (
      <View className='ls__cell ls__cell--dice'>
        {NINE.map((i) => (
          <View key={i} className={PIPS[x.text].includes(i) ? 'ls__pip' : ''} />
        ))}
      </View>
    )
  return (
    <View className={`ls__cell ${kind === 'grid' ? `lt__cell--${x.tone}` : 'ls__cell--track'} ${x.tone === 'empty' ? 'ls__cell--empty' : ''}`}>
      <Text>{x.text === '·' ? '' : x.text}</Text>
    </View>
  )
}

/** 讲解动画（S31 §4a）：一张斜着看的桌面，东西在上面摆放、移动、翻面。玩家点了才播放 */
export default function Scene({ frames, art }: { frames: LessonScene[]; art: Art }) {
  const { t } = useT()
  const [at, setAt] = useState(0)
  const [playing, setPlaying] = useState(false)
  const { pieces, height } = useMemo(() => layoutScene(frames), [frames])
  // 板块上立着总部、轨道上立着指示物时，上面多留一点
  const tall = pieces.some((p) => p.kind === 'marker' || (p.kind === 'grid' && p.at.some((a) => a?.item.badge)))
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
      <View className={`ls__view ${tall ? 'ls__view--tall' : ''}`}>
        <View className={`ls__table ${x.out ? 'ls__table--out' : ''}`} style={{ height: em(height) }}>
          {pieces.map((p, i) => {
            const { spot, state } = spotAt(p, n)
            const lift = state === 'before' ? -90 : 0
            return (
              <View
                key={p.key}
                className={`ls__piece ls__piece--${p.kind} ls__piece--${state} ${state === 'on' && spot.item.hot ? 'ls__piece--hot' : ''}`}
                style={{ width: em(spot.w), height: em(spot.h), zIndex: i, transform: `translate(${em(spot.x)}, ${em(spot.y + lift)})` }}
              >
                <Face kind={p.kind} x={spot.item} art={art} />
                {spot.item.badge && <Badge name={spot.item.badge} art={art} />}
              </View>
            )
          })}
        </View>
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
          <View className='btn btn--ghost btn--small' onClick={play}>
            {playing ? t('暂停') : n === end ? t('重新播放') : t('播放')}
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
