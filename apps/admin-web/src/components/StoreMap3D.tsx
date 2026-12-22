import { dictLabel } from '@boardgame/labels'
import { layoutMap, LEGEND, spinGesture, type MapElement, type Piece, type SceneTable } from '@boardgame/store-map'
import '@boardgame/store-map/store-map.css'
import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { useT } from '../i18n'
import { type Floor, type FloorTable } from './FloorMap'

/**
 * 门店地图（S14e；S14h 起和顾客首页 C-01 用同一套 @boardgame/store-map）：立体等距视角或同一场景俯视，
 * "全店"各层分解叠放。点桌在图下显示这张桌的状态。只显示桌位状态和在桌桌游，不画人。
 */
export function StoreMap3D({ floor, level, tilt, height = 520 }: { floor: Floor; level: string; tilt: boolean; height?: number }) {
  const { t } = useT()
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [picked, setPicked] = useState<FloorTable>()
  // 立体图横向拖动旋转（S14h-AC-12）；拖动过后松手不当点桌
  const [spin, setSpin] = useState(0)
  const [dragging, setDragging] = useState(false)
  const spinRef = useRef(0)
  spinRef.current = spin
  const gesture = useRef(spinGesture(() => spinRef.current, setSpin)).current
  const dragged = useRef(false)
  const canSpin = tilt || (level === 'all' && floor.floors.length > 1)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const ro = new ResizeObserver(() => setWidth(Math.round(el.clientWidth)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const byId = new Map(floor.tables.map((tb) => [tb.id, tb]))
  const rooms = layoutMap(
    { cols: floor.cols, rows: floor.rows, floors: floor.floors, elements: floor.elements as unknown as MapElement[], tables: floor.tables as SceneTable[] },
    { level, tilt, width: width || 600, height, picked: picked?.id, spin }
  )
  const css = (s: Record<string, string>) => s as CSSProperties

  const draw = (p: Piece) => {
    if (p.chip) {
      const { code, text, bg, size, num } = p.chip
      if (num)
        return (
          <div key={p.key} className='m3__num' style={css({ ...p.style, color: num.color, fontSize: `${size}px` })}>
            {code}
          </div>
        )
      if (!bg)
        return (
          <div key={p.key} className='m3__ground' style={css(p.style)}>
            {text}
          </div>
        )
      return (
        <div key={p.key} className='m3__pin' style={css(p.style)}>
          <div className='m3__chip' style={{ background: bg, fontSize: size ?? 10 }}>
            {code && <span className='m3__chip-code'>{code}</span>}
            {text && <span>{text}</span>}
          </div>
          <div className='m3__tip' style={{ borderTopColor: bg }} />
        </div>
      )
    }
    const tb = p.table ? byId.get(p.table) : undefined
    return (
      <div
        key={p.key}
        className={`m3__p ${tb ? 'm3__p--table' : ''}`}
        style={css(p.style)}
        onClick={tb ? () => !dragged.current && setPicked(picked?.id === tb.id ? undefined : tb) : undefined}
      >
        {p.kids?.map((k, i) => <div key={i} className='m3__k' style={css(k)} />)}
      </div>
    )
  }

  return (
    <div>
      <div
        ref={ref}
        className={`m3 ${canSpin ? 'm3--spin' : ''} ${dragging ? 'm3--drag' : ''}`}
        style={{ height }}
        onPointerDown={(e) => {
          if (!canSpin) return
          dragged.current = false
          gesture.start(e.clientX, e.clientY)
        }}
        onPointerMove={(e) => {
          if (!canSpin || !e.buttons) return
          if (gesture.move(e.clientX, e.clientY) && !dragging) {
            setDragging(true)
            e.currentTarget.setPointerCapture(e.pointerId)
          }
        }}
        onPointerUp={() => {
          dragged.current = gesture.end()
          setDragging(false)
        }}
        onPointerCancel={() => {
          gesture.end()
          setDragging(false)
        }}
      >
        {canSpin && (
          <div className='m3__ctl' onPointerDown={(e) => e.stopPropagation()}>
            <div className={`m3__reset ${dragging ? 'm3__reset--drag' : ''}`} role='button' aria-label={t('回正')} title={t('回正')} onClick={() => setSpin(0)}>
              <div className='m3__needle' style={{ transform: `rotate(${spin}deg)` }} />
            </div>
          </div>
        )}
        {rooms.map((r) => (
          <div
            key={r.code}
            className='m3__room'
            style={css({ width: `${r.width}px`, height: `${r.height}px`, marginLeft: `${-r.width / 2}px`, marginTop: `${-r.height / 2}px`, transform: r.transform, '--m3-bz': r.bz })}
          >
            {r.pieces.map(draw)}
            {r.tag && (
              <div className='m3__pin' style={css(r.tag.style)}>
                <div className='m3__chip m3__chip--floor' style={{ background: r.tag.bg }}>
                  <span className='m3__chip-code'>{r.tag.code}</span>
                  <span>{r.tag.text}</span>
                </div>
                <div className='m3__tip' style={{ borderTopColor: r.tag.bg }} />
              </div>
            )}
          </div>
        ))}
      </div>
      <div className='m3-legend'>
        {LEGEND.map((l) => (
          <span key={l.status} className='m3-legend__item'>
            <span className='m3-legend__ring' style={{ borderColor: l.ring, borderStyle: l.dashed ? 'dashed' : 'solid' }} />
            {t(l.text)}
          </span>
        ))}
      </div>
      {picked && (
        <div style={{ marginTop: 8, textAlign: 'center', fontSize: 13 }}>
          {picked.code}
          {picked.name ? ` · ${picked.name}` : ''} · {t('{{n}} 人桌', { n: picked.capacity })} · {dictLabel('str.floor_status', picked.status)}
          {picked.status === 'BUSY' && picked.games.length > 0 ? t(' · 在玩：{{games}}', { games: picked.games.join('、') }) : ''}
        </div>
      )}
    </div>
  )
}
