import { layoutMap, LEGEND, spinGesture, type MapElement, type Piece, type SceneTable } from '@boardgame/store-map'
import '@boardgame/store-map/store-map.css'
import { Text, View, type ITouchEvent } from '@tarojs/components'
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { layout } from '@/adapters'
import { useT } from '@/i18n'
import type { Floor, FloorTable } from '@/services/games'

/** 地图高度范围（像素）：按屏幕剩余高度撑满，但不太矮也不太高 */
const MIN_H = 270
const MAX_H = 900
/** 地图下面默认留给图例、模式入口和底部标签栏的高度 */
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
  below = BELOW,
  children,
  onTable
}: {
  floor: Floor
  level: string
  tilt?: boolean
  picked?: string
  /** 地图下沿到屏幕底部要留多高 */
  below?: number
  /** 右上角指南针下面的其他按钮 */
  children?: ReactNode
  onTable?: (t: FloorTable) => void
}) {
  const { t } = useT()
  const [box, setBox] = useState({ width: 0, height: 0 })
  // 立体图横向拖动旋转（S14h-AC-12）；竖向仍滚动页面；拖动过后松手不当点桌
  const [spin, setSpin] = useState(0)
  const [dragging, setDragging] = useState(false)
  const spinRef = useRef(0)
  spinRef.current = spin
  const gesture = useRef(spinGesture(() => spinRef.current, setSpin)).current
  const dragged = useRef(false)
  const canSpin = tilt || (level === 'all' && floor.floors.length > 1)
  // Taro 把 onTouch* 的参数标成通用事件，实际带 touches
  const touch = (e: unknown) => {
    const te = e as ITouchEvent
    return te.touches[0] ?? te.changedTouches[0]
  }
  // 电脑浏览器里用鼠标拖（H5 才有；小程序走上面的触摸）
  useEffect(() => {
    if (!canSpin) return
    return layout.onMouseDrag('.m3', {
      start: (x, y) => {
        dragged.current = false
        gesture.start(x, y)
      },
      move: (x, y) => {
        if (gesture.move(x, y)) setDragging(true)
      },
      end: () => {
        dragged.current = gesture.end()
        setDragging(false)
      }
    })
  }, [canSpin, gesture])
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>
    const read = () => {
      clearTimeout(timer)
      timer = setTimeout(
        () =>
          layout.measure('.m3').then((r) => {
            if (!r[0]?.width) return
            // 地图高度 = 屏幕剩下的高度（扣掉下面的图例、入口和标签栏）
            setBox({ width: Math.round(r[0].width), height: Math.round(layout.viewport().height - r[0].top - below) })
          }),
        150
      )
    }
    read()
    const off = layout.onResize(read)
    return () => {
      clearTimeout(timer)
      off()
    }
  }, [below])

  const byId = new Map(floor.tables.map((ft) => [ft.id, ft]))
  const height = Math.max(MIN_H, Math.min(MAX_H, box.height || 420))
  const rooms = layoutMap(
    { cols: floor.cols, rows: floor.rows, floors: floor.floors, elements: floor.elements as unknown as MapElement[], tables: floor.tables as SceneTable[] },
    { level, tilt, width: box.width || 330, height, picked, spin }
  )

  // 桌号气泡 / 平面图桌号也能点：包里的气泡只带短编号，按短编号找桌（楼层签不走这里）
  const byShort = new Map(floor.tables.map((ft) => [ft.short_code, ft]))
  const pick = (code: string) => {
    const tb = byShort.get(code)
    return tb && onTable ? () => !dragged.current && onTable(tb) : undefined
  }

  const draw = (p: Piece) => {
    if (p.chip) {
      const { code, text, bg, size, num } = p.chip
      if (num)
        return (
          <View key={p.key} className='m3__num' style={{ ...p.style, color: num.color, fontSize: `${size}px`, pointerEvents: 'auto' }} onClick={pick(code)}>
            <Text>{code}</Text>
          </View>
        )
      if (!bg)
        return (
          <View key={p.key} className='m3__ground' style={p.style}>
            <Text>{text}</Text>
          </View>
        )
      return (
        <View key={p.key} className='m3__pin' style={p.style}>
          <View
            className='m3__chip'
            style={{ background: bg, fontSize: `${size ?? 10}px`, ...(pick(code) ? { pointerEvents: 'auto' as const } : {}) }}
            onClick={pick(code)}
          >
            {code && <Text className='m3__chip-code'>{code}</Text>}
            {text && <Text>{text}</Text>}
          </View>
          <View className='m3__tip' style={{ borderTopColor: bg }} />
        </View>
      )
    }
    const tb = p.table ? byId.get(p.table) : undefined
    return (
      <View
        key={p.key}
        className={`m3__p ${tb ? 'm3__p--table' : ''}`}
        style={p.style}
        onClick={tb && onTable ? () => !dragged.current && onTable(tb) : undefined}
      >
        {p.kids?.map((k, i) => <View key={i} className='m3__k' style={k} />)}
      </View>
    )
  }

  return (
    <>
      <View className='m3__ctl'>
        {canSpin && (
          <View className={`m3__reset ${dragging ? 'm3__reset--drag' : ''}`} aria-label={t('回正')} onClick={() => setSpin(0)}>
            <View className='m3__needle' style={{ transform: `rotate(${spin}deg)` }} />
          </View>
        )}
        {children}
      </View>
      <View
        className={`m3 ${canSpin ? 'm3--spin' : ''} ${dragging ? 'm3--drag' : ''}`}
        style={{ height: `${height}px` }}
        onTouchStart={
          canSpin
            ? (e) => {
                dragged.current = false
                gesture.start(touch(e).clientX, touch(e).clientY)
              }
            : undefined
        }
        onTouchMove={
          canSpin
            ? (e) => {
                // 页面只会竖向滚动（样式 touch-action: pan-y），横向拖动不用拦默认行为
                if (gesture.move(touch(e).clientX, touch(e).clientY) && !dragging) setDragging(true)
              }
            : undefined
        }
        onTouchEnd={
          canSpin
            ? () => {
                dragged.current = gesture.end()
                setDragging(false)
              }
            : undefined
        }
      >
        {rooms.map((r) => (
          <View
            key={r.code}
            className='m3__room'
            style={
              {
                width: `${r.width}px`,
                height: `${r.height}px`,
                marginLeft: `${-r.width / 2}px`,
                marginTop: `${-r.height / 2}px`,
                transform: r.transform,
                '--m3-bz': r.bz
              } as CSSProperties
            }
          >
            {r.pieces.map(draw)}
            {r.tag && (
              <View className='m3__pin' style={r.tag.style}>
                <View className='m3__chip m3__chip--floor' style={{ background: r.tag.bg }}>
                  <Text className='m3__chip-code' style={{ fontWeight: 900 }}>
                    {r.tag.code}
                  </Text>
                  <Text>{r.tag.text}</Text>
                </View>
                <View className='m3__tip' style={{ borderTopColor: r.tag.bg }} />
              </View>
            )}
          </View>
        ))}
      </View>
    </>
  )
}

/** 图例（和光圈同样的圆环） */
export function StoreMapLegend() {
  const { t } = useT()
  return (
    <View className='m3-legend'>
      {LEGEND.map((l) => (
        <Text key={l.status} className='m3-legend__item'>
          <Text className='m3-legend__ring' style={{ borderColor: l.ring, borderStyle: l.dashed ? 'dashed' : 'solid' }} />
          {t(l.text)}
        </Text>
      ))}
    </View>
  )
}
