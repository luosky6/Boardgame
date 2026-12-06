import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Button, Input, InputNumber, MessagePlugin, Select, Space, Typography } from 'tdesign-react'
import { api, errorText, unwrap, ApiError } from '../../api'
import { Cell, elementStyle, type LayoutElement } from '../../components/FloorMap'

type Kind = 'TABLE' | 'SHELF' | 'WALL' | 'DOOR' | 'LABEL'
type El = LayoutElement & { key: number; kind: Kind }

const CELL = 22
const KIND_TEXT: Record<Kind, string> = { TABLE: '桌位', SHELF: '货架', WALL: '墙', DOOR: '门', LABEL: '文字' }
const DEFAULT_SIZE: Record<Kind, [number, number]> = { TABLE: [4, 3], SHELF: [6, 1], WALL: [8, 1], DOOR: [3, 1], LABEL: [4, 1] }

let seq = 0
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))

/**
 * M-04 地图编辑器（S10b，STR-05）：网格画布（40 × 24 格），拖动移动并吸附到格；右侧改位置、大小、文字。
 * 保存是整张图替换，版本不一致时提示刷新。顾客首页（C-01）和 M-01 都用这张图。
 */
export function LayoutEditor() {
  const qc = useQueryClient()
  const layout = useQuery({ queryKey: ['layout'], queryFn: () => unwrap(api.GET('/api/v1/str/layout')) })
  const { data: tables = [] } = useQuery({ queryKey: ['tables'], queryFn: () => unwrap(api.GET('/api/v1/str/tables')) })
  const { data: shelves = [] } = useQuery({ queryKey: ['shelves'], queryFn: () => unwrap(api.GET('/api/v1/str/shelves')) })
  const [els, setEls] = useState<El[]>([])
  const [version, setVersion] = useState(0)
  const [selected, setSelected] = useState<number>()
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const drag = useRef<{ key: number; px: number; py: number; x: number; y: number } | undefined>(undefined)

  useEffect(() => {
    if (!layout.data) return
    setEls(layout.data.elements.map((e) => ({ ...e, kind: e.kind as Kind, key: ++seq })))
    setVersion(layout.data.version)
    setDirty(false)
  }, [layout.data])

  const cols = layout.data?.cols ?? 40
  const rows = layout.data?.rows ?? 24
  const cur = els.find((e) => e.key === selected)
  const update = (key: number, patch: Partial<El>) => {
    setEls((list) =>
      list.map((e) => {
        if (e.key !== key) return e
        const n = { ...e, ...patch }
        n.w = clamp(n.w, 1, cols)
        n.h = clamp(n.h, 1, rows)
        n.x = clamp(n.x, 0, cols - n.w)
        n.y = clamp(n.y, 0, rows - n.h)
        return n
      })
    )
    setDirty(true)
  }
  const add = (kind: Kind, ref_id?: string) => {
    const [w, h] = DEFAULT_SIZE[kind]
    const el: El = { key: ++seq, kind, ref_id: ref_id ?? null, label: kind === 'DOOR' ? '门' : kind === 'LABEL' ? '文字' : null, x: 0, y: 0, w, h }
    setEls((l) => [...l, el])
    setSelected(el.key)
    setDirty(true)
  }
  const remove = (key: number) => {
    setEls((l) => l.filter((e) => e.key !== key))
    setSelected(undefined)
    setDirty(true)
  }

  const placed = new Set(els.map((e) => e.ref_id).filter(Boolean))
  const tableName = new Map(tables.map((t) => [t.id, t.short_code]))
  const shelfName = new Map(shelves.map((s) => [s.id, s.name || s.code]))
  const text = (e: El) => (e.kind === 'TABLE' ? tableName.get(e.ref_id ?? '') : e.kind === 'SHELF' ? shelfName.get(e.ref_id ?? '') : e.label) ?? ''

  const onDown = (e: React.PointerEvent, el: El) => {
    e.preventDefault()
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    drag.current = { key: el.key, px: e.clientX, py: e.clientY, x: el.x, y: el.y }
    setSelected(el.key)
  }
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current
    if (!d) return
    const x = d.x + Math.round((e.clientX - d.px) / CELL)
    const y = d.y + Math.round((e.clientY - d.py) / CELL)
    const el = els.find((i) => i.key === d.key)
    if (el && (el.x !== x || el.y !== y)) update(d.key, { x, y })
  }
  const onUp = () => {
    drag.current = undefined
  }

  const save = async () => {
    setSaving(true)
    try {
      const out = await unwrap(
        api.PUT('/api/v1/str/layout', {
          body: { version, elements: els.map(({ kind, ref_id, label, x, y, w, h }) => ({ kind, ref_id: ref_id || null, label: label || null, x, y, w, h })) }
        })
      )
      qc.setQueryData(['layout'], out)
      qc.invalidateQueries({ queryKey: ['floor'] })
      MessagePlugin.success('地图已保存')
    } catch (e) {
      MessagePlugin.error(e instanceof ApiError && e.status === 409 ? '地图已被别人修改，请点「放弃修改」后重新编辑' : errorText(e))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Space align='start' style={{ width: '100%' }}>
      <Space direction='vertical' style={{ width: 180 }}>
        <Typography.Text strong>添加</Typography.Text>
        <Select
          placeholder='桌位（未摆放的）'
          value={undefined}
          options={tables.filter((t) => !placed.has(t.id)).map((t) => ({ label: `${t.code}${t.name ? ` ${t.name}` : ''}`, value: t.id }))}
          onChange={(v) => add('TABLE', String(v))}
        />
        <Select
          placeholder='货架（未摆放的）'
          value={undefined}
          options={shelves.filter((s) => !s.parent_id && !placed.has(s.id)).map((s) => ({ label: s.name || s.code, value: s.id }))}
          onChange={(v) => add('SHELF', String(v))}
        />
        <Space>
          {(['WALL', 'DOOR', 'LABEL'] as Kind[]).map((k) => (
            <Button key={k} size='small' variant='outline' onClick={() => add(k)}>
              {KIND_TEXT[k]}
            </Button>
          ))}
        </Space>
        <Typography.Text theme='secondary'>拖动元素移动；选中后在右侧改大小。没摆到地图上的桌位，顾客首页会在地图下方按列表显示。</Typography.Text>
      </Space>

      <div
        style={{
          position: 'relative',
          width: cols * CELL,
          height: rows * CELL,
          border: '1px solid #ddd',
          backgroundColor: '#fafafa',
          backgroundImage: 'linear-gradient(#eee 1px, transparent 1px), linear-gradient(90deg, #eee 1px, transparent 1px)',
          backgroundSize: `${CELL}px ${CELL}px`,
          touchAction: 'none'
        }}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerDown={(e) => e.target === e.currentTarget && setSelected(undefined)}
      >
        {els.map((el) => (
          <Cell
            key={el.key}
            el={el}
            cell={CELL}
            data-testid={`layout-el-${el.kind}`}
            style={{ ...elementStyle(el.kind), cursor: 'move', outline: el.key === selected ? '2px solid #e37318' : undefined, opacity: 0.95 }}
            onPointerDown={(e) => onDown(e, el)}
          >
            {text(el)}
          </Cell>
        ))}
      </div>

      <Space direction='vertical' style={{ width: 200 }}>
        <Typography.Text strong>{cur ? `${KIND_TEXT[cur.kind]} ${text(cur)}` : '未选中'}</Typography.Text>
        {cur && (
          <>
            {(['x', 'y', 'w', 'h'] as const).map((k) => (
              <Space key={k} align='center'>
                <span style={{ width: 40, display: 'inline-block' }}>{{ x: '左', y: '上', w: '宽', h: '高' }[k]}</span>
                <InputNumber size='small' theme='normal' value={cur[k]} min={k === 'w' || k === 'h' ? 1 : 0} onChange={(v) => update(cur.key, { [k]: Number(v) })} />
              </Space>
            ))}
            {(cur.kind === 'WALL' || cur.kind === 'DOOR' || cur.kind === 'LABEL') && (
              <Input size='small' maxlength={16} placeholder='文字（可空）' value={cur.label ?? ''} onChange={(v) => update(cur.key, { label: String(v) })} />
            )}
            <Button size='small' theme='danger' variant='outline' onClick={() => remove(cur.key)}>
              删除
            </Button>
          </>
        )}
        <Space style={{ marginTop: 16 }}>
          <Button loading={saving} disabled={!dirty} onClick={save}>
            保存地图
          </Button>
          <Button variant='outline' disabled={!dirty} onClick={() => layout.refetch().then((r) => r.data && (setEls(r.data.elements.map((e) => ({ ...e, kind: e.kind as Kind, key: ++seq }))), setVersion(r.data.version), setDirty(false)))}>
            放弃修改
          </Button>
        </Space>
        <Typography.Text theme='secondary'>
          {els.length} 个元素 · 版本 {version}
          {dirty ? ' · 未保存' : ''}
        </Typography.Text>
      </Space>
    </Space>
  )
}
