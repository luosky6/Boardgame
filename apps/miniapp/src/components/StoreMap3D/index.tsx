import { layoutMap, LEGEND, type MapElement, type Piece, type SceneTable } from '@boardgame/store-map'
import '@boardgame/store-map/store-map.css'
import { Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { layout } from '@/adapters'
import type { Floor, FloorTable } from '@/services/games'

/** 地图高度范围（像素）：按屏幕剩余高度撑满，但不太矮也不太高 */
const MIN_H = 300
const MAX_H = 900
/** 地图下面还要留给图例、模式入口和底部标签栏的高度 */
const BELOW = 150

/**
 * 门店地图（S14c；S14h 按 C-01 定稿重画，和后台 M-01 共用 @boardgame/store-map）：立体是等距视角，平面是同一场景俯视；
 * "全店"把各层分解叠放，只标楼层不标桌。这里只量容器、把面片画出来。只显示桌位状态，不画人（privacy.md）。
 */
export default function StoreMap3D({
  floor,
  level,
  tilt = true,
  picked,
  onTable
}: {
  floor: Floor
  level: string
  tilt?: boolean
  picked?: string
  onTable?: (t: FloorTable) => void
}) {
  const [box, setBox] = useState({ width: 0, height: 0 })
  useEffect(() => {
    let t: ReturnType<typeof setTimeout>
    const read = () => {
      clearTimeout(t)
      t = setTimeout(
        () =>
          layout.measure('.m3').then((r) => {
            if (!r[0]?.width) return
            // 地图高度 = 屏幕剩下的高度（扣掉下面的图例、入口和标签栏）
            setBox({ width: Math.round(r[0].width), height: Math.round(layout.viewport().height - r[0].top - BELOW) })
          }),
        150
      )
    }
    read()
    const off = layout.onResize(read)
    return () => {
      clearTimeout(t)
      off()
    }
  }, [])

  const byId = new Map(floor.tables.map((t) => [t.id, t]))
  const height = Math.max(MIN_H, Math.min(MAX_H, box.height || 420))
  const rooms = layoutMap(
    { cols: floor.cols, rows: floor.rows, floors: floor.floors, elements: floor.elements as unknown as MapElement[], tables: floor.tables as SceneTable[] },
    { level, tilt, width: box.width || 330, height, picked }
  )

  const draw = (p: Piece) => {
    if (p.chip) {
      const { code, text, bg, size } = p.chip
      if (!bg)
        return (
          <View key={p.key} className='m3__ground' style={p.style}>
            <Text>{text}</Text>
          </View>
        )
      return (
        <View key={p.key} className='m3__pin' style={p.style}>
          <View className='m3__chip' style={{ background: bg, fontSize: `${size ?? 10}px` }}>
            {code && <Text className='m3__chip-code'>{code}</Text>}
            {text && <Text>{text}</Text>}
          </View>
          <View className='m3__tip' style={{ borderTopColor: bg }} />
        </View>
      )
    }
    const t = p.table ? byId.get(p.table) : undefined
    return (
      <View key={p.key} className={`m3__p ${t ? 'm3__p--table' : ''}`} style={p.style} onClick={t && onTable ? () => onTable(t) : undefined}>
        {p.kids?.map((k, i) => <View key={i} className='m3__k' style={k} />)}
      </View>
    )
  }

  return (
    <View className='m3' style={{ height: `${height}px` }}>
      {rooms.map((r) => (
        <View
          key={r.code}
          className='m3__room'
          style={{ width: `${r.width}px`, height: `${r.height}px`, marginLeft: `${-r.width / 2}px`, marginTop: `${-r.height / 2}px`, transform: r.transform }}
        >
          {r.pieces.map(draw)}
          {r.tag && (
            <View className='m3__pin' style={r.tag.style}>
              <View className='m3__chip m3__chip--floor' style={{ background: r.tag.bg }}>
                <Text className='m3__chip-code'>{r.tag.code}</Text>
                <Text>{r.tag.text}</Text>
              </View>
              <View className='m3__tip' style={{ borderTopColor: r.tag.bg }} />
            </View>
          )}
        </View>
      ))}
    </View>
  )
}

/** 图例（和光圈同样的圆环） */
export function StoreMapLegend() {
  return (
    <View className='m3-legend'>
      {LEGEND.map((l) => (
        <Text key={l.status} className='m3-legend__item'>
          <Text className='m3-legend__ring' style={{ borderColor: l.ring, borderStyle: l.dashed ? 'dashed' : 'solid' }} />
          {l.text}
        </Text>
      ))}
    </View>
  )
}
