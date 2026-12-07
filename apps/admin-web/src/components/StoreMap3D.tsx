import './store-map-3d.css'
import type { Floor, FloorTable, LayoutElement } from './FloorMap'

/** 一格多少像素 */
const CELL = 12
/** 全店视图里层与层之间的高度 */
const LEVEL_GAP = 150

/** 每种元素立起来的高度（以格为单位），与顾客首页 C-01 的立体图一致 */
const HEIGHT: Record<string, number> = {
  ROOM: 0,
  DOOR: 0,
  LABEL: 0,
  STAIRS: 0.3,
  TABLE: 0.9,
  DESK: 1.3,
  PLANT: 1.4,
  SHELF: 2.6,
  WINDOW: 2.2,
  WALL: 2.2
}
const LAYER: Record<string, number> = { ROOM: 0, WALL: 1, WINDOW: 2, DOOR: 2, SHELF: 3, DESK: 3, PLANT: 3, STAIRS: 3, TABLE: 4, LABEL: 5 }

const px = (n: number) => `${n}px`

/**
 * 立体门店图（S14e，M-01 实时桌况）：与顾客首页同一套画法（CSS 3D 楼板，墙、货架、前台、桌子立起来），
 * "全店"把各层上下叠放。只显示桌位状态和在玩的桌游，不画人。
 */
export function StoreMap3D({ floor, level }: { floor: Floor; level: string }) {
  const tables = new Map(floor.tables.map((t) => [t.id, t]))
  const elements = floor.elements as unknown as (LayoutElement & { id?: string })[]
  const levels = level === 'all' ? floor.floors.map((f) => f.code) : [level]
  const W = floor.cols * CELL
  const H = floor.rows * CELL
  const stacked = levels.length > 1
  const lift = stacked ? (levels.length - 1) * LEVEL_GAP : 0

  const el = (e: LayoutElement, key: string) => {
    const t: FloorTable | undefined = e.kind === 'TABLE' && e.ref_id ? tables.get(e.ref_id) : undefined
    if (e.kind === 'TABLE' && !t) return null
    const round = e.kind === 'TABLE' && e.shape === 'ROUND'
    const w = e.w * CELL
    const d = e.h * CELL
    const h = Math.round((HEIGHT[e.kind] ?? 1) * CELL)
    const tone = t ? t.status : e.kind
    return (
      <div
        key={key}
        className={`m3__el m3--${tone} ${round ? 'm3__el--round' : ''}`}
        style={{ left: px(e.x * CELL), top: px(e.y * CELL), width: px(w), height: px(d), transform: e.rotation ? `rotateZ(${e.rotation}deg)` : undefined }}
        title={t ? `${t.short_code} · ${t.status}${t.games.length ? ` · ${t.games.join('、')}` : ''}` : (e.label ?? undefined)}
      >
        {h > 0 && !round && (
          <>
            <div className='m3__side m3__side--s' style={{ top: px(d - h), height: px(h) }} />
            <div className='m3__side m3__side--e' style={{ left: px(w - h), width: px(h) }} />
          </>
        )}
        {round && <div className='m3__leg' style={{ height: px(h) }} />}
        <div className='m3__top' style={{ transform: `translateZ(${h}px)` }}>
          {t ? (
            <>
              <span className='m3__code'>{t.short_code}</span>
              {t.status === 'BUSY' && t.games[0] && w >= 4 * CELL && <span className='m3__game'>{t.games[0]}</span>}
            </>
          ) : (
            e.label && e.kind !== 'WALL' && e.kind !== 'WINDOW' && <span className='m3__label'>{e.label}</span>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className='m3' style={{ height: px(stacked ? 380 + lift * 0.6 : 380) }}>
      <div
        className='m3__room'
        style={{
          width: px(W),
          height: px(H),
          transform: `translateY(${px(stacked ? lift * 0.32 : 10)}) rotateX(55deg) rotateZ(-30deg) scale(${stacked ? 0.8 : 0.95})`
        }}
      >
        {levels.map((code, i) => {
          const name = floor.floors.find((f) => f.code === code)?.name
          const here = elements
            .map((e, k) => ({ e, k }))
            .filter(({ e }) => (e.floor ?? '1F') === code)
            .sort((a, b) => (LAYER[a.e.kind] ?? 3) - (LAYER[b.e.kind] ?? 3) || a.k - b.k)
          return (
            <div key={code} className='m3__level' style={{ width: px(W), height: px(H), transform: `translateZ(${i * LEVEL_GAP}px)` }}>
              <div className='m3__slab' />
              {here.map(({ e, k }) => el(e, e.id ?? String(k)))}
              {stacked && (
                <div className='m3__tag' style={{ transform: `translateZ(${CELL * 4}px)` }}>
                  {name ? `${code} ${name}` : code}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
