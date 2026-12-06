import { Text, View } from '@tarojs/components'
import { FLOOR_STATUS, type Floor, type FloorTable } from '@/services/games'
import './index.scss'

const pct = (n: number, of: number) => `${(n / of) * 100}%`

interface Element {
  id: string
  kind: string
  ref_id?: string | null
  label?: string | null
  x: number
  y: number
  w: number
  h: number
}

/**
 * 门店地图（S10b，C-01）：按百分比定位，随屏幕宽度缩放；不依赖 DOM 测量（小程序可用）。
 * 桌位颜色区分状态；使用中的桌显示第一个桌游名。只有桌位状态和桌游，不显示人（privacy.md）。
 */
export default function FloorMap({ floor, onTable }: { floor: Floor; onTable?: (t: FloorTable) => void }) {
  const tables = new Map(floor.tables.map((t) => [t.id, t]))
  const elements = floor.elements as unknown as Element[]
  return (
    <View>
      <View className='floor-map' style={{ paddingBottom: pct(floor.rows, floor.cols) }}>
        {elements.map((e) => {
          const t = e.kind === 'TABLE' && e.ref_id ? tables.get(e.ref_id) : undefined
          if (e.kind === 'TABLE' && !t) return null
          const cls = t ? t.status : e.kind
          return (
            <View
              key={e.id}
              className={`floor-map__el floor-map__el--${cls}`}
              style={{ left: pct(e.x, floor.cols), top: pct(e.y, floor.rows), width: pct(e.w, floor.cols), height: pct(e.h, floor.rows) }}
              onClick={t && onTable ? () => onTable(t) : undefined}
            >
              {t ? (
                <>
                  <Text className='floor-map__code'>{t.short_code}</Text>
                  {t.status === 'BUSY' && t.games[0] ? <Text>{t.games[0]}</Text> : e.h > 1 && <Text>{FLOOR_STATUS[t.status]}</Text>}
                </>
              ) : (
                (e.label || e.kind === 'SHELF') && <Text>{e.label || '货架'}</Text>
              )}
            </View>
          )
        })}
      </View>
      <View className='floor-legend'>
        {(['FREE', 'BUSY', 'HELD', 'OFF'] as const).map((s) => (
          <Text key={s}>
            <Text className={`floor-legend__dot floor-map__el--${s}`} />
            {FLOOR_STATUS[s]}
          </Text>
        ))}
      </View>
    </View>
  )
}
