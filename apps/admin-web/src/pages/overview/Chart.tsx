import { useState } from 'react'

/**
 * 单序列小图（M-01）：折线（在店人数曲线）或柱（每日人次）。单序列不画图例，标题说明是什么；
 * 悬停显示十字线 / 高亮和数值。颜色用 TDesign 品牌色，文字用文本色。
 */
export interface Point {
  label: string // x 轴和提示里的文字
  value: number
}

const W = 640
const H = 180
const PAD = { l: 32, r: 8, t: 12, b: 24 }
const COLOR = 'var(--td-brand-color)'
const GRID = 'var(--td-component-stroke)'
const INK = 'var(--td-text-color-secondary)'

export function MiniChart({ kind, points, unit }: { kind: 'line' | 'bar'; points: Point[]; unit: string }) {
  const [hover, setHover] = useState<number>()
  if (!points.length) return null
  const max = Math.max(1, ...points.map((p) => p.value))
  const top = Math.ceil(max / 2) * 2 || 2
  const iw = W - PAD.l - PAD.r
  const ih = H - PAD.t - PAD.b
  const n = points.length
  const step = kind === 'bar' ? iw / n : iw / Math.max(1, n - 1)
  const x = (i: number) => PAD.l + (kind === 'bar' ? step * i + step / 2 : step * i)
  const y = (v: number) => PAD.t + ih - (v / top) * ih
  const every = Math.max(1, Math.ceil(n / 8))

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const px = ((e.clientX - rect.left) / rect.width) * W
    const i = kind === 'bar' ? Math.floor((px - PAD.l) / step) : Math.round((px - PAD.l) / step)
    setHover(i >= 0 && i < n ? i : undefined)
  }
  const h = hover !== undefined ? points[hover] : undefined
  return (
    <div style={{ position: 'relative' }}>
      <svg viewBox={`0 0 ${W} ${H}`} width='100%' role='img' onMouseMove={onMove} onMouseLeave={() => setHover(undefined)}>
        {[0, top / 2, top].map((v) => (
          <g key={v}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} stroke={GRID} strokeWidth={1} />
            <text x={PAD.l - 6} y={y(v) + 4} textAnchor='end' fontSize={11} fill={INK}>
              {v}
            </text>
          </g>
        ))}
        {kind === 'line' ? (
          <polyline fill='none' stroke={COLOR} strokeWidth={2} strokeLinejoin='round' points={points.map((p, i) => `${x(i)},${y(p.value)}`).join(' ')} />
        ) : (
          points.map((p, i) => {
            const bw = Math.max(2, Math.min(28, step - 2))
            const bh = Math.max(0, y(0) - y(p.value))
            return (
              <path
                key={i}
                d={roundedTop(x(i) - bw / 2, y(p.value), bw, bh, Math.min(4, bw / 2, bh))}
                fill={COLOR}
                opacity={hover === undefined || hover === i ? 1 : 0.55}
              />
            )
          })
        )}
        {points.map((p, i) =>
          i % every === 0 ? (
            <text key={i} x={x(i)} y={H - 6} textAnchor={x(i) > W - PAD.r - 24 ? 'end' : x(i) < PAD.l + 24 ? 'start' : 'middle'} fontSize={11} fill={INK}>
              {p.label}
            </text>
          ) : null
        )}
        {kind === 'line' && h && hover !== undefined && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={PAD.t + ih} stroke={INK} strokeDasharray='3 3' />
            <circle cx={x(hover)} cy={y(h.value)} r={4} fill={COLOR} stroke='var(--td-bg-color-container)' strokeWidth={2} />
          </g>
        )}
      </svg>
      {h && hover !== undefined && (
        <div
          style={{
            position: 'absolute',
            top: 0,
            left: `${(x(hover) / W) * 100}%`,
            transform: 'translateX(-50%)',
            background: 'var(--td-bg-color-container)',
            border: `1px solid ${GRID}`,
            borderRadius: 4,
            padding: '2px 8px',
            fontSize: 12,
            pointerEvents: 'none',
            whiteSpace: 'nowrap'
          }}
        >
          {h.label}：{h.value} {unit}
        </div>
      )}
    </div>
  )
}

/** 顶部 r 圆角、底部贴基线的柱 */
function roundedTop(x: number, y: number, w: number, h: number, r: number): string {
  if (h <= 0) return ''
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`
}
