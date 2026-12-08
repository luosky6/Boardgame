import type { ReactNode } from 'react'
import './detail.css'

/**
 * 后台详情页通用块（抽屉、弹层里的二三级界面用）：与小程序店员端同一套视觉——
 * 浅灰底上放白色圆角卡片，卡片标题 15/700，右上角放卡片内操作；状态用带颜色的胶囊；
 * 信息用“标签 : 值”两列网格；空状态一行小字。
 * 用法：Drawer 加 className='detail-drawer'，内容包在 <Detail> 里。
 */

export type Tone = 'green' | 'blue' | 'orange' | 'red' | 'gray' | 'violet'

export function Detail({ children }: { children: ReactNode }) {
  return <div className='detail'>{children}</div>
}

export function Pill({ tone = 'gray', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`detail-pill detail-pill--${tone}`}>{children}</span>
}

/** 头部卡片：封面（可选）+ 标题行（名称、状态胶囊、右侧操作）+ 副标题 + 数字格 */
export function DetailHead(props: {
  cover?: string | null
  coverText?: string
  title: ReactNode
  code?: ReactNode
  status?: ReactNode
  sub?: ReactNode
  actions?: ReactNode
  stats?: { label: string; value: ReactNode }[]
}) {
  const { cover, coverText, title, code, status, sub, actions, stats } = props
  return (
    <section className='detail-card detail-head'>
      <div className='detail-head__top'>
        {cover !== undefined &&
          (cover ? <img className='detail-head__cover' src={cover} alt='' /> : <div className='detail-head__cover detail-head__cover--empty'>{coverText}</div>)}
        <div className='detail-head__main'>
          {code && <div className='detail-head__code'>{code}</div>}
          <div className='detail-head__title'>
            <span>{title}</span>
            {status}
          </div>
          {sub && <div className='detail-head__sub'>{sub}</div>}
        </div>
        {actions && <div className='detail-head__actions'>{actions}</div>}
      </div>
      {stats && stats.length > 0 && (
        <div
          className='detail-stats'
          style={{
            gridTemplateColumns: `repeat(${stats.length}, minmax(0, 1fr))`
          }}
        >
          {stats.map((s) => (
            <div key={s.label} className='detail-stat'>
              <div className='detail-stat__value'>{s.value}</div>
              <div className='detail-stat__label'>{s.label}</div>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

/** 分块卡片：标题 + 右上角操作（文字按钮）+ 内容 */
export function Section({ title, extra, children, flush }: { title: ReactNode; extra?: ReactNode; children: ReactNode; flush?: boolean }) {
  return (
    <section className={`detail-card detail-section ${flush ? 'detail-section--flush' : ''}`}>
      <header className='detail-section__head'>
        <h3>{title}</h3>
        {extra && <div className='detail-section__extra'>{extra}</div>}
      </header>
      <div className='detail-section__body'>{children}</div>
    </section>
  )
}

/** 两列“标签 : 值”网格；值为空的项自动跳过 */
export function InfoGrid({ items }: { items: [string, ReactNode][] }) {
  const shown = items.filter(([, v]) => v !== undefined && v !== null && v !== '' && v !== false)
  return (
    <dl className='detail-info'>
      {shown.map(([k, v]) => (
        <div key={k} className='detail-info__item'>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className='detail-empty'>{children}</div>
}
