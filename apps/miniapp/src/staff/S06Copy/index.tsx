import { Button, Input, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import Cover from '@/components/Cover'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import { COPY_STATUS, MAINT_KIND, placement, STAFF_TRANSITIONS, type CopyDetail, type CopyPublic, type CopyStatus } from '@/services/games'
import { yuan } from '@/services/money'
import { inspections } from '@/services/inspections'
import { ses, type BoardTable } from '@/services/ses'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const TAG_KIND = { NFC: 'NFC', QR: '二维码', UHF: 'UHF' } as const
const fmt = (iso: string) => new Date(iso).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })

const TZ = 'Asia/Shanghai'
const dayOf = (d: Date) => d.toLocaleDateString('zh-CN', { timeZone: TZ })
/** 只显示 hh:mm；不是今天的加 MM/DD */
const shortTime = (iso: string) => {
  const d = new Date(iso)
  const hm = d.toLocaleTimeString('zh-CN', { timeZone: TZ, hour12: false, hour: '2-digit', minute: '2-digit' })
  if (dayOf(d) === dayOf(new Date())) return hm
  const md = d.toLocaleDateString('zh-CN', { timeZone: TZ, month: '2-digit', day: '2-digit' }).replace(/-/g, '/')
  return `${md} ${hm}`
}
const locAction = (type: string, code?: string | null) =>
  type === 'TABLE' ? `登记到 ${code ?? ''}`.trim() : type === 'SHELF' ? '归位' : (code ?? type)

const END_REASON: Record<string, string> = {
  MOVED: '改桌',
  CORRECTED: '修正桌号',
  RESHELVED: '归位',
  TABLE_RELEASED: '桌位释放',
  MAINTENANCE: '送修'
}

/**
 * S-06 库存详情：编号、作品版本、状态、归属货架层、标签、位置历史；送检、送修、上架（可填备注）。
 * S6：登记在桌 / 改桌（选开台的桌）、归位；配件清单、维修记录、在桌历史。
 * S12b：在架时可以租出、已租出时去归还验收（S-15）。
 * 参数 id，或 tag（扫盒子码 / 从 C-03 转来）。退役、改归属层、发标签、编辑配件清单在后台 M-05 做。
 */
export default function S06Copy() {
  usePageView('S-06')
  const { params } = useRouter()
  const { can } = useSession({ staff: true })
  const [copy, setCopy] = useState<CopyDetail>()
  const [error, setError] = useState('')
  const [target, setTarget] = useState<CopyStatus>()
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [tables, setTables] = useState<BoardTable[]>()
  const [correct, setCorrect] = useState(false)

  const load = useCallback(async () => {
    try {
      let id = params.id
      if (!id && params.tag) id = (await call<CopyPublic>(`/api/v1/gam/tags/${encodeURIComponent(params.tag)}`)).id
      if (!id) return setError('链接不完整')
      setCopy(await call<CopyDetail>(`/api/v1/gam/copies/${id}`))
    } catch (e) {
      if (e instanceof ApiError && e.status === 410) setError('这个标签已失效，请到后台重新发放')
      else setError(errorText(e))
    }
  }, [params.id, params.tag])
  useEffect(() => {
    load()
  }, [load])

  /** S13c：发起配件检查（已有未完成的就直接打开那一条） */
  const inspect = async () => {
    if (!copy) return
    try {
      const t = await inspections.create(copy.id)
      nav.to(`${ROUTES.staff.S16Inspections}?id=${t.id}`)
    } catch (e) {
      if (e instanceof ApiError && e.code === 'GAM_INSPECTION_OPEN') {
        const [open] = await inspections.list('OPEN', copy.id)
        if (open) return nav.to(`${ROUTES.staff.S16Inspections}?id=${open.id}`)
      }
      toast(errorText(e))
    }
  }

  const submit = async () => {
    if (!copy || !target) return
    setBusy(true)
    try {
      const out = await call<CopyDetail>(`/api/v1/gam/copies/${copy.id}/status`, {
        method: 'POST',
        body: { status: target, reason: note.trim() || null, version: copy.version }
      })
      setCopy(out)
      setTarget(undefined)
      setNote('')
      toast(`已改为${COPY_STATUS[out.status]}`)
    } catch (e) {
      toast(errorText(e))
      if (e instanceof ApiError && e.status === 409) load()
    } finally {
      setBusy(false)
    }
  }

  const pickTable = async (fix: boolean) => {
    try {
      const board = await ses.board()
      setTables(board.tables.filter((t) => t.session_id && t.table_id !== copy?.table_id))
      setCorrect(fix)
    } catch (e) {
      toast(errorText(e))
    }
  }

  const placeTo = async (t: BoardTable) => {
    if (!copy) return
    try {
      const out = await placement.place(copy.id, { table_id: t.table_id, correct })
      setTables(undefined)
      toast(out.warnings[0] ?? `已登记到 ${t.code}`)
      load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  const reshelve = async () => {
    if (!copy || !(await confirm('归位', `${copy.code} 已放回货架？`))) return
    try {
      await placement.reshelve([copy.id])
      toast('已归位')
      load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  const placeable = copy && ['ON_SHELF', 'ON_TABLE', 'TO_RESHELVE'].includes(copy.status)
  const onTable = copy && (copy.status === 'ON_TABLE' || copy.status === 'TO_RESHELVE')

  const tagOk = (k: keyof typeof TAG_KIND) => (copy?.tags.some((t) => t.kind === k && t.status === 'ACTIVE') ? '✓' : '—')
  const ops: { key: string; label: string; cls: string; on: () => void }[] = []
  if (copy) {
    if (placeable && can('gam.placement.manage'))
      ops.push({ key: 'place', label: copy.status === 'ON_TABLE' ? '改桌' : '登记在桌', cls: 'btn--ghost', on: () => pickTable(false) })
    if (copy.status === 'ON_TABLE' && can('gam.placement.manage'))
      ops.push({ key: 'fix', label: '修正桌号', cls: 'btn--ghost', on: () => pickTable(true) })
    if (onTable && can('gam.reshelve')) ops.push({ key: 'reshelve', label: '归位', cls: 'btn--soft', on: reshelve })
    if (can('gam.copy.status'))
      for (const t of STAFF_TRANSITIONS[copy.status])
        ops.push({
          key: t.to,
          label: t.label,
          cls: target === t.to ? 'btn--primary' : t.to === 'MAINTENANCE' ? 'btn--danger' : 'btn--ghost',
          on: () => setTarget(target === t.to ? undefined : t.to)
        })
    if (can('gam.rental') && (copy.status === 'ON_SHELF' || copy.status === 'RENTED'))
      ops.push({
        key: 'rent',
        label: copy.status === 'RENTED' ? '归还验收' : '租出',
        cls: copy.status === 'RENTED' ? 'btn--primary' : 'btn--ghost',
        on: () => nav.to(`${ROUTES.staff.S15Rentals}?copy=${copy.id}`)
      })
    if (can('gam.copy.status') && (copy.status === 'ON_SHELF' || copy.status === 'INSPECTION'))
      ops.push({ key: 'inspect', label: '发起配件检查', cls: 'btn--ghost s06__long', on: inspect })
  }
  return (
    <View className='page s06'>
      {error && (
        <View className='card center'>
          <Text className='error'>{error}</Text>
        </View>
      )}
      {copy && (
        <View>
          <View className='card bell-clear' style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
            <Cover name={copy.title_name} url={copy.title_cover_url} large />
            <View className='list__main'>
              <Text className='page__title s06__title'>
                {copy.title_name}
              </Text>
              <Text className='muted'>
                {copy.code} · {copy.edition_name}（{copy.language}）
              </Text>
              <View>
                <Text className={`tag ${copy.status === 'ON_SHELF' ? 'tag--success' : copy.status === 'MAINTENANCE' ? 'tag--danger' : 'tag--brand'}`}>
                  {COPY_STATUS[copy.status]}
                  {copy.table_code ? ` · ${copy.status === 'ON_TABLE' ? '' : '原在 '}${copy.table_code}` : ''}
                </Text>
              </View>
            </View>
          </View>

          <View className='list'>
            <View className='kv'>
              <Text className='kv__k'>归属货架层</Text>
              <Text className='kv__v'>{copy.home_shelf_code ?? '未设置'}</Text>
            </View>
            <View className='kv'>
              <Text className='kv__k'>标签</Text>
              <Text className='kv__v'>
                NFC {tagOk('NFC')}　二维码 {tagOk('QR')}
                {copy.tags.some((t) => t.kind === 'UHF') ? `　UHF ${tagOk('UHF')}` : ''}
              </Text>
            </View>
            <View className='kv'>
              <Text className='kv__k'>配件清单</Text>
              <Text className='kv__v'>{copy.manifest?.items.length ? `${copy.manifest.items.length} 项` : '还没有录入'}</Text>
            </View>
            <View className='kv'>
              <Text className='kv__k'>累计在桌</Text>
              <Text className='kv__v'>{copy.placements?.length ?? 0} 次</Text>
            </View>
            {copy.note && (
              <View className='kv'>
                <Text className='kv__k'>备注</Text>
                <Text className='kv__v'>{copy.note}</Text>
              </View>
            )}
          </View>

          {ops.length > 0 && (
            <View className='ops ops--3'>
              {ops.map((o) => (
                <Text key={o.key} className={`btn btn--small ${o.cls}`} onClick={o.on}>
                  {o.label}
                </Text>
              ))}
            </View>
          )}

          {tables && (
            <View className='list'>
              <View className='list__head'>
                <Text>{correct ? '选择正确的桌号' : '选择开台的桌'}</Text>
                <Text className='muted' onClick={() => setTables(undefined)}>
                  取消
                </Text>
              </View>
              {tables.length === 0 && (
                <View className='list__row'>
                  <Text className='muted'>没有其他开台的桌</Text>
                </View>
              )}
              {tables.map((t) => (
                <View key={t.table_id} className='list__row' onClick={() => placeTo(t)}>
                  <Text className='list__main list__title'>{t.code}</Text>
                  <Text className='muted'>{t.seats.length} 人 ›</Text>
                </View>
              ))}
            </View>
          )}

          {target && (
            <View className='card'>
              <Input className='field' placeholder='备注（选填，例如缺了哪些配件）' maxlength={200} value={note} onInput={(e) => setNote(e.detail.value)} />
              <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
                确认改为{COPY_STATUS[target]}
              </Button>
            </View>
          )}

          <View className='list'>
            <View className='list__head'>
              <Text>位置历史</Text>
            </View>
            <View style={{ paddingTop: '8px' }}>
              {copy.locations.length === 0 && <Text className='muted'>暂无</Text>}
              {copy.locations.map((l, i) => (
                <View key={`${l.location_id}-${l.from_at}`} className='s06-hist'>
                  <View className='s06-hist__rail'>
                    <Text className={`s06-hist__dot ${l.to_at ? '' : 's06-hist__dot--now'}`} />
                    {i < copy.locations.length - 1 && <Text className='s06-hist__line' />}
                  </View>
                  <View className='s06-hist__body'>
                    <Text className={`s06-hist__main ${l.to_at ? '' : 's06-hist__main--now'}`}>
                      {shortTime(l.from_at)} {locAction(l.location_type, l.location_code)}
                    </Text>
                    <Text className='s06-hist__sub'>{l.to_at ? `至 ${shortTime(l.to_at)}` : '当前'}</Text>
                  </View>
                </View>
              ))}
            </View>
          </View>

          {(copy.placements?.length ?? 0) > 0 && (
            <View className='list'>
              <View className='list__head'>
                <Text>在桌记录</Text>
              </View>
              {copy.placements?.map((p) => (
                <View key={p.id} className='list__row'>
                  <View className='list__main'>
                    <Text className='list__title'>
                      {p.table_code} · {p.placed_by_type === 'USER' ? '顾客登记' : p.placed_by_type === 'RFID' ? 'RFID' : '店员登记'}
                    </Text>
                    <Text className='muted'>
                      {fmt(p.placed_at)}
                      {p.end_reason ? ` · ${END_REASON[p.end_reason] ?? p.end_reason}` : '（当前）'}
                    </Text>
                  </View>
                </View>
              ))}
            </View>
          )}

          <View className='list'>
            <View className='list__head'>
              <Text>配件清单</Text>
            </View>
            {!copy.manifest?.items.length && (
              <View className='list__row'>
                <Text className='muted'>还没有录入（后台 M-05 编辑）</Text>
              </View>
            )}
            {copy.manifest?.items.map((i, n) => (
              <View key={n} className='kv'>
                <Text className='kv__k'>{i.name}</Text>
                <Text className='kv__v'>×{i.qty}</Text>
              </View>
            ))}
          </View>

          {(copy.maintenance?.length ?? 0) > 0 && (
            <View className='list'>
              <View className='list__head'>
                <Text>维修记录</Text>
              </View>
              {copy.maintenance?.map((m) => (
                <View key={m.id} className='list__row'>
                  <View className='list__main'>
                    <Text className='list__title'>
                      {MAINT_KIND[m.kind]} · {m.description}
                    </Text>
                    <Text className='muted'>
                      {fmt(m.opened_at)} {m.closed_at ? `至 ${fmt(m.closed_at)}` : '（进行中）'}
                    </Text>
                  </View>
                  <Text className='muted'>{m.cost_fen != null ? yuan(m.cost_fen) : ''}</Text>
                </View>
              ))}
            </View>
          )}

          <View className='list'>
            <View className='list__head'>
              <Text>标签</Text>
            </View>
            {copy.tags.length === 0 && (
              <View className='list__row'>
                <Text className='muted'>还没有发放标签</Text>
              </View>
            )}
            {copy.tags.map((t) => (
              <View key={t.id} className='list__row'>
                <Text className='list__main'>
                  {TAG_KIND[t.kind]}
                  {t.epc ? ` ${t.epc}` : ''}
                </Text>
                <Text className='muted'>{t.status === 'ACTIVE' ? `有效 · ${fmt(t.bound_at)}` : `已撤销 · ${fmt(t.revoked_at ?? t.bound_at)}`}</Text>
              </View>
            ))}
          </View>
        </View>
      )}
    </View>
  )
}
