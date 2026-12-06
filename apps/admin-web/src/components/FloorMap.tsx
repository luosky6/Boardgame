import type { CSSProperties, ReactNode } from 'react'
import type { Schemas } from '../api'

export type Floor = Schemas['FloorOut']
export type FloorTable = Schemas['FloorTable']
export type LayoutElement = { kind: string; ref_id?: string | null; label?: string | null; x: number; y: number; w: number; h: number }

export const FLOOR_STATUS: Record<FloorTable['status'], string> = { FREE: '空闲', BUSY: '使用中', HELD: '已预留', OFF: '停用' }

/** 地图元素的样式（M-01 显示和 M-04 编辑器共用）。桌位按状态着色，状态未知时按空闲画。 */
export function elementStyle(kind: string, status?: FloorTable['status']): CSSProperties {
  if (kind === 'WALL') return { background: '#8c8c8c', color: '#fff' }
  if (kind === 'DOOR') return { background: '#fff', border: '1px dashed #8c8c8c', color: '#666' }
  if (kind === 'LABEL') return { color: '#666' }
  if (kind === 'SHELF') return { background: '#f0e6d2', border: '1px solid #d9c7a3', color: '#7a5c2e', borderRadius: 4 }
  const base: CSSProperties = { borderRadius: 4 }
  switch (status) {
    case 'BUSY':
      return { ...base, background: 'var(--td-brand-color)', color: '#fff' }
    case 'HELD':
      return { ...base, background: '#fff', border: '2px dashed var(--td-warning-color)', color: 'var(--td-warning-color)' }
    case 'OFF':
      return { ...base, background: '#f0f0f0', border: '1px solid #a6a6a6', color: '#a6a6a6' }
    default:
      return { ...base, background: '#fff', border: '2px solid var(--td-success-color)', color: 'var(--td-success-color)' }
  }
}

export function Cell({ el, cell, style, children, ...rest }: { el: LayoutElement; cell: number; style?: CSSProperties; children?: ReactNode } & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      {...rest}
      style={{
        position: 'absolute',
        left: el.x * cell,
        top: el.y * cell,
        width: el.w * cell,
        height: el.h * cell,
        boxSizing: 'border-box',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        overflow: 'hidden',
        fontSize: 12,
        lineHeight: 1.2,
        textAlign: 'center',
        userSelect: 'none',
        ...style
      }}
    >
      {children}
    </div>
  )
}

/** 门店实时地图（M-01，只读）：桌位状态和在桌桌游，不显示人。 */
export function FloorMap({ floor, cell = 20 }: { floor: Floor; cell?: number }) {
  const tables = new Map(floor.tables.map((t) => [t.id, t]))
  const elements = floor.elements as unknown as (LayoutElement & { id: string })[]
  return (
    <div style={{ position: 'relative', width: floor.cols * cell, height: floor.rows * cell, background: '#fafafa', border: '1px solid #e7e7e7' }}>
      {elements.map((e) => {
        const t = e.kind === 'TABLE' && e.ref_id ? tables.get(e.ref_id) : undefined
        if (e.kind === 'TABLE' && !t) return null
        return (
          <Cell key={e.id} el={e} cell={cell} style={elementStyle(e.kind, t?.status)} title={t ? `${t.code} ${FLOOR_STATUS[t.status]}${t.games.length ? `：${t.games.join('、')}` : ''}` : undefined}>
            {t ? (
              <>
                <b>{t.short_code}</b>
                <span>{t.status === 'BUSY' && t.games[0] ? t.games[0] : FLOOR_STATUS[t.status]}</span>
              </>
            ) : (
              e.label || (e.kind === 'SHELF' ? '货架' : '')
            )}
          </Cell>
        )
      })}
    </div>
  )
}
