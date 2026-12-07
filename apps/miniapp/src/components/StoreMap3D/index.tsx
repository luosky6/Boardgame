import { Text, View } from '@tarojs/components'
import type { Floor, FloorTable } from '@/services/games'
import { boxesOf, type Box3D, type MapElement } from '@/services/floorMap'
import './index.scss'

/** 一格多少像素（行内样式直接用屏幕像素，不经设计稿换算） */
const CELL = 8
/** 全店视图里层与层之间的高度 */
const LEVEL_GAP = 120

const px = (n: number) => `${n}px`

/**
 * 立体门店地图（S14c，C-01）：CSS 3D 把每层平面图画成有厚度的楼板，墙、货架、前台、桌子立起来；
 * "全店"把各层按顺序叠起来。数据就是 S14b 的地图；只显示桌位状态和在玩的桌游，不画人（privacy.md）。
 */
export default function StoreMap3D({ floor, level, onTable }: { floor: Floor; level: string; onTable?: (t: FloorTable) => void }) {
  const tables = new Map(floor.tables.map((t) => [t.id, t]))
  const elements = floor.elements as unknown as MapElement[]
  const levels = level === 'all' ? floor.floors.map((f) => f.code) : [level]
  const W = floor.cols * CELL
  const H = floor.rows * CELL
  const stacked = levels.length > 1
  const lift = stacked ? (levels.length - 1) * LEVEL_GAP : 0

  const box = (b: Box3D) => {
    const t = b.kind === 'TABLE' && b.ref_id ? tables.get(b.ref_id) : undefined
    if (b.kind === 'TABLE' && !t) return null
    const tone = t ? t.status : b.kind
    return (
      <View
        key={b.id}
        className={`m3__el m3--${tone} ${b.round ? 'm3__el--round' : ''}`}
        style={{ left: px(b.x), top: px(b.y), width: px(b.w), height: px(b.d), transform: b.rotation ? `rotateZ(${b.rotation}deg)` : undefined }}
        onClick={t && onTable ? () => onTable(t) : undefined}
      >
        {b.h > 0 && !b.round && (
          <>
            <View className='m3__side m3__side--s' style={{ top: px(b.d - b.h), height: px(b.h) }} />
            <View className='m3__side m3__side--e' style={{ left: px(b.w - b.h), width: px(b.h) }} />
          </>
        )}
        {b.round && <View className='m3__leg' style={{ height: px(b.h) }} />}
        <View className='m3__top' style={{ transform: `translateZ(${b.h}px)` }}>
          {t ? (
            <>
              <Text className='m3__code'>{t.short_code}</Text>
              {t.status === 'BUSY' && t.games[0] && b.w >= 4 * CELL && <Text className='m3__game'>{t.games[0]}</Text>}
            </>
          ) : (
            b.label && b.kind !== 'WALL' && b.kind !== 'WINDOW' && <Text className='m3__label'>{b.label}</Text>
          )}
        </View>
      </View>
    )
  }

  return (
    <View className='m3' style={{ height: px(stacked ? 300 + lift * 0.6 : 300) }}>
      <View
        className='m3__room'
        style={{
          width: px(W),
          height: px(H),
          transform: `translateY(${px(stacked ? lift * 0.32 : 10)}) rotateX(55deg) rotateZ(-30deg) scale(${stacked ? 0.78 : 0.95})`
        }}
      >
        {levels.map((code, i) => {
          const name = floor.floors.find((f) => f.code === code)?.name
          return (
            <View key={code} className='m3__level' style={{ width: px(W), height: px(H), transform: `translateZ(${i * LEVEL_GAP}px)` }}>
              <View className='m3__slab' />
              {boxesOf(elements, code, CELL).map(box)}
              {stacked && (
                <View className='m3__tag' style={{ transform: `translateZ(${CELL * 4}px)` }}>
                  <Text>{name ? `${code} ${name}` : code}</Text>
                </View>
              )}
            </View>
          )
        })}
      </View>
    </View>
  )
}
