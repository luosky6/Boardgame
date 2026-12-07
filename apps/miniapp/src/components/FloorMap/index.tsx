import { Text, View } from '@tarojs/components'
import { useState } from 'react'
import { FLOOR_STATUS, type Floor, type FloorTable } from '@/services/games'
import { currentFloor, floorElements, type MapElement } from '@/services/floorMap'
import './index.scss'

const pct = (n: number, of: number) => `${(n / of) * 100}%`

/**
 * 门店地图（S10b，C-01；S14b 分楼层、圆桌、旋转、区域楼梯等）：按百分比定位，随屏幕宽度缩放；不依赖 DOM 测量（小程序可用）。
 * 多于一层时上方切换楼层。桌位颜色区分状态；使用中的桌显示第一个桌游名。只有桌位状态和桌游，不显示人（privacy.md）。
 */
export default function FloorMap({ floor, onTable, level: controlled }: { floor: Floor; onTable?: (t: FloorTable) => void; level?: string }) {
  const [picked, setPicked] = useState<string>()
  // 外部指定楼层时（C-01 自己有楼层切换）不再显示内部的切换
  const level = currentFloor(floor.floors, controlled ?? picked)
  const tables = new Map(floor.tables.map((t) => [t.id, t]))
  const elements = floorElements(floor.elements as unknown as MapElement[], level)
  return (
    <View>
      {!controlled && floor.floors.length > 1 && (
        <View className='seg floor-map__floors'>
          {floor.floors.map((f) => (
            <View key={f.code} className={`seg__item ${f.code === level ? 'seg__item--active' : ''}`} onClick={() => setPicked(f.code)}>
              <Text>{f.name ? `${f.code} ${f.name}` : f.code}</Text>
            </View>
          ))}
        </View>
      )}
      <View className='floor-map' style={{ paddingBottom: pct(floor.rows, floor.cols) }}>
        {elements.map((e) => {
          const t = e.kind === 'TABLE' && e.ref_id ? tables.get(e.ref_id) : undefined
          if (e.kind === 'TABLE' && !t) return null
          const cls = t ? t.status : e.kind
          const round = e.kind === 'TABLE' && e.shape === 'ROUND'
          return (
            <View
              key={e.id}
              className={`floor-map__el floor-map__el--${cls} ${round ? 'floor-map__el--round' : ''}`}
              style={{
                left: pct(e.x, floor.cols),
                top: pct(e.y, floor.rows),
                width: pct(e.w, floor.cols),
                height: pct(e.h, floor.rows),
                transform: e.rotation ? `rotate(${e.rotation}deg)` : undefined
              }}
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
      {!controlled && <FloorLegend />}
    </View>
  )
}

/** 桌位状态图例（平面图和立体图共用） */
export function FloorLegend() {
  return (
    <View className='floor-legend'>
      {(['FREE', 'BUSY', 'HELD', 'OFF'] as const).map((s) => (
        <Text key={s}>
          <Text className={`floor-legend__dot floor-map__el--${s}`} />
          {FLOOR_STATUS[s]}
        </Text>
      ))}
    </View>
  )
}
