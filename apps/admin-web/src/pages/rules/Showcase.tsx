import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, InputNumber, Select } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'
import { useAllTitles } from '../games/shared'
import './showcase.css'

type Settings = Schemas['ShowcaseSettings']
type Strategy = NonNullable<Settings['strategy']>

const STRATEGIES: { key: Strategy; name: string; desc: string }[] = [
  { key: 'PLAYS', name: '游玩次数', desc: '统计周期内上桌次数最多' },
  { key: 'POPULAR', name: '人气', desc: '想玩加入数 × 2 + 游玩次数' },
  { key: 'RATING', name: '评分', desc: '评分人数 ≥ 3 的按平均分' },
  { key: 'MANUAL', name: '店长手动', desc: '只显示下面选定的作品' }
]

/** 桌游库首页展示（S16 spec §3.1，配置 gam.showcase；定稿 AdminShowcase）：顾客端桌游库首页"热门 / 人气 / 高分 / 推荐"一段的选法。 */
export function ShowcaseRules() {
  const { data } = useQuery({ queryKey: ['showcase-settings'], queryFn: () => unwrap(api.GET('/api/v1/gam/showcase-settings')) })
  const { data: titles = [] } = useAllTitles()
  const [form, setForm] = useState<Settings>()
  const [adding, setAdding] = useState(false)
  const [dragFrom, setDragFrom] = useState<number>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])

  const save = useWrite(() => unwrap(api.PUT('/api/v1/gam/showcase-settings', { body: form! })), [['showcase-settings']], '已保存')

  if (!form) return null
  const strategy = form.strategy ?? 'PLAYS'
  const picks = form.manual_ids ?? []
  const byId = new Map(titles.map((t) => [t.id, t]))
  const pickable = titles.filter((t) => t.listed && (t.arrival_status ?? 'ARRIVED') === 'ARRIVED' && !picks.includes(t.id))
  const setPicks = (ids: string[]) => setForm({ ...form, manual_ids: ids })
  // 拖动排序：把 from 位置的作品放到 to 位置，其余顺序不变
  const reorder = (from: number, to: number) => {
    if (from === to || from < 0 || to < 0) return
    const next = [...picks]
    const [x] = next.splice(from, 1)
    next.splice(to, 0, x)
    setPicks(next)
  }

  return (
    <div className='showcase'>
      <div className='showcase__card'>
        <div className='showcase__head'>
          <h1>桌游库首页展示</h1>
          <span>规则 › 桌游库</span>
        </div>
        <div className='showcase__rule' />
        <div className='showcase__grid'>
          <span className='showcase__label'>展示策略</span>
          <div role='radiogroup' aria-label='展示策略' className='showcase__modes'>
            {STRATEGIES.map((m) => (
              <button
                key={m.key}
                type='button'
                role='radio'
                aria-checked={strategy === m.key}
                className={`showcase__mode ${strategy === m.key ? 'showcase__mode--on' : ''}`}
                onClick={() => setForm({ ...form, strategy: m.key })}
              >
                <span className='showcase__mode-name'>{m.name}</span>
                <span className='showcase__help'>{m.desc}</span>
              </button>
            ))}
          </div>

          <span className='showcase__label'>统计周期</span>
          <div className='showcase__line'>
            <Select
              style={{ width: 120 }}
              disabled={strategy === 'MANUAL'}
              value={form.window_days ?? 30}
              options={[30, 7, 90].map((d) => ({ label: `近 ${d} 天`, value: d }))}
              onChange={(v) => setForm({ ...form, window_days: Number(v) as Settings['window_days'] })}
            />
            <span className='showcase__help'>"店长手动"不用</span>
          </div>

          <span className='showcase__label'>展示数量</span>
          <div className='showcase__line'>
            <InputNumber style={{ width: 72 }} theme='normal' min={2} max={20} value={form.count ?? 6} onChange={(v) => setForm({ ...form, count: Number(v) })} />
            <span className='showcase__help'>款，双列显示，建议偶数</span>
          </div>

          <span className='showcase__label'>手动推荐</span>
          <div className='showcase__picks'>
            {picks.map((id, i) => {
              const t = byId.get(id)
              return (
                <div
                  key={id}
                  className='showcase__pick'
                  draggable
                  onDragStart={() => setDragFrom(i)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => {
                    if (dragFrom !== undefined) reorder(dragFrom, i)
                    setDragFrom(undefined)
                  }}
                  onDragEnd={() => setDragFrom(undefined)}
                >
                  <svg aria-hidden='true' className='showcase__grip' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' strokeWidth='2' strokeLinecap='round'>
                    <path d='M8 6h.01M8 12h.01M8 18h.01M16 6h.01M16 12h.01M16 18h.01' />
                  </svg>
                  <span className='showcase__pick-code'>{t?.code ?? '—'}</span>
                  <span className='showcase__pick-name'>{t?.name ?? '（作品已删除）'}</span>
                  <button type='button' onClick={() => setPicks(picks.filter((x) => x !== id))}>
                    移除
                  </button>
                </div>
              )
            })}
            {adding ? (
              <Select
                autofocus
                filterable
                style={{ width: 360 }}
                placeholder='搜索作品名称或编号'
                options={pickable.map((t) => ({ label: `${t.code} ${t.name}`, value: t.id }))}
                onChange={(v) => {
                  setPicks([...picks, String(v)])
                  setAdding(false)
                }}
                onBlur={() => setAdding(false)}
              />
            ) : (
              <button type='button' className='showcase__add' disabled={picks.length >= 20} onClick={() => setAdding(true)}>
                ＋ 添加作品
              </button>
            )}
            <span className='showcase__help'>拖动调整顺序。选其他策略时，这里的作品排在最前面，其余按策略补满。</span>
          </div>

          <span className='showcase__label'>最新到店</span>
          <div className='showcase__line'>
            <span>到店</span>
            <InputNumber style={{ width: 64 }} theme='normal' min={1} max={180} value={form.new_days ?? 30} onChange={(v) => setForm({ ...form, new_days: Number(v) })} />
            <span>天内的作品显示在"最新到店"</span>
          </div>
        </div>

        <div className='showcase__actions'>
          <Button variant='outline' onClick={() => data && setForm(data)}>
            取消
          </Button>
          <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
            保存
          </Button>
        </div>
      </div>
    </div>
  )
}
