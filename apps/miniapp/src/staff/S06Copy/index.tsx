import { Button, Input, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import { COPY_STATUS, MAINT_KIND, placement, STAFF_TRANSITIONS, type CopyDetail, type CopyPublic, type CopyStatus } from '@/services/games'
import { yuan } from '@/services/money'
import { inspections } from '@/services/inspections'
import { ses, type BoardTable } from '@/services/ses'
import { usePageView } from '@/hooks/usePageView'

const TAG_KIND = { NFC: 'NFC', QR: '二维码', UHF: 'UHF' } as const
const fmt = (iso: string) => new Date(iso).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })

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

  return (
    <View className='page'>
      {error && (
        <View className='card center'>
          <Text className='error'>{error}</Text>
        </View>
      )}
      {copy && (
        <View>
          <View className='card'>
            <View className='page__title'>
              <Text>{copy.title_name}</Text>
            </View>
            <View className='row'>
              <Text>编号</Text>
              <Text>{copy.code}</Text>
            </View>
            <View className='row'>
              <Text>版本</Text>
              <Text>
                {copy.edition_name}（{copy.language}）
              </Text>
            </View>
            <View className='row'>
              <Text>状态</Text>
              <Text className={copy.status === 'ON_SHELF' ? '' : 'error'}>{COPY_STATUS[copy.status]}</Text>
            </View>
            {copy.table_code && (
              <View className='row'>
                <Text>{copy.status === 'ON_TABLE' ? '所在桌' : '原在桌'}</Text>
                <Text>{copy.table_code}</Text>
              </View>
            )}
            <View className='row'>
              <Text>归属货架层</Text>
              <Text>{copy.home_shelf_code ?? '未设置'}</Text>
            </View>
            {copy.note && (
              <View className='muted'>
                <Text>备注：{copy.note}</Text>
              </View>
            )}
          </View>

          {placeable && (can('gam.placement.manage') || (onTable && can('gam.reshelve'))) && (
            <View className='card'>
              <View className='row'>
                {can('gam.placement.manage') && (
                  <Button size='mini' onClick={() => pickTable(false)}>
                    {copy.status === 'ON_TABLE' ? '改桌' : '登记在桌'}
                  </Button>
                )}
                {copy.status === 'ON_TABLE' && can('gam.placement.manage') && (
                  <Button size='mini' onClick={() => pickTable(true)}>
                    修正桌号
                  </Button>
                )}
                {onTable && can('gam.reshelve') && (
                  <Button size='mini' type='primary' onClick={reshelve}>
                    归位
                  </Button>
                )}
              </View>
              {tables && (
                <View>
                  <Text className='muted'>{correct ? '选择正确的桌号' : '选择开台的桌'}</Text>
                  {tables.length === 0 && <Text className='muted'>没有其他开台的桌</Text>}
                  {tables.map((t) => (
                    <View key={t.table_id} className='row' onClick={() => placeTo(t)}>
                      <Text>{t.code}</Text>
                      <Text className='muted'>{t.seats.length} 人 ›</Text>
                    </View>
                  ))}
                  <Button size='mini' onClick={() => setTables(undefined)}>
                    取消
                  </Button>
                </View>
              )}
            </View>
          )}

          {can('gam.rental') && (copy.status === 'ON_SHELF' || copy.status === 'RENTED') && (
            <View className='card'>
              <Button size='mini' type={copy.status === 'RENTED' ? 'primary' : 'default'} onClick={() => nav.to(`${ROUTES.staff.S15Rentals}?copy=${copy.id}`)}>
                {copy.status === 'RENTED' ? '归还验收' : '租出'}
              </Button>
            </View>
          )}

          {can('gam.copy.status') && (copy.status === 'ON_SHELF' || copy.status === 'INSPECTION') && (
            <View className='card'>
              <Button size='mini' onClick={inspect}>
                配件检查
              </Button>
            </View>
          )}

          {can('gam.copy.status') && STAFF_TRANSITIONS[copy.status].length > 0 && (
            <View className='card'>
              <View className='row'>
                {STAFF_TRANSITIONS[copy.status].map((t) => (
                  <Button key={t.to} size='mini' type={target === t.to ? 'primary' : 'default'} onClick={() => setTarget(target === t.to ? undefined : t.to)}>
                    {t.label}
                  </Button>
                ))}
              </View>
              {target && (
                <View>
                  <Input className='field' placeholder='备注（选填，例如缺了哪些配件）' maxlength={200} value={note} onInput={(e) => setNote(e.detail.value)} />
                  <Button size='mini' type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
                    确认改为{COPY_STATUS[target]}
                  </Button>
                </View>
              )}
            </View>
          )}

          <View className='card'>
            <View className='card__title'>
              <Text>配件清单</Text>
            </View>
            {!copy.manifest?.items.length && <Text className='muted'>还没有录入（后台 M-05 编辑）</Text>}
            {copy.manifest?.items.map((i, n) => (
              <View key={n} className='row'>
                <Text>{i.name}</Text>
                <Text className='muted'>×{i.qty}</Text>
              </View>
            ))}
          </View>

          {(copy.maintenance?.length ?? 0) > 0 && (
            <View className='card'>
              <View className='card__title'>
                <Text>维修记录</Text>
              </View>
              {copy.maintenance?.map((m) => (
                <View key={m.id}>
                  <View className='row'>
                    <Text>
                      {MAINT_KIND[m.kind]} · {m.description}
                    </Text>
                    <Text className='muted'>{m.cost_fen != null ? yuan(m.cost_fen) : ''}</Text>
                  </View>
                  <Text className='muted'>
                    {fmt(m.opened_at)} {m.closed_at ? `至 ${fmt(m.closed_at)}` : '（进行中）'}
                  </Text>
                </View>
              ))}
            </View>
          )}

          {(copy.placements?.length ?? 0) > 0 && (
            <View className='card'>
              <View className='card__title'>
                <Text>在桌记录</Text>
              </View>
              {copy.placements?.map((p) => (
                <View key={p.id} className='row'>
                  <Text>
                    {p.table_code} · {p.placed_by_type === 'USER' ? '顾客登记' : p.placed_by_type === 'RFID' ? 'RFID' : '店员登记'}
                  </Text>
                  <Text className='muted'>
                    {fmt(p.placed_at)}
                    {p.end_reason ? ` · ${END_REASON[p.end_reason] ?? p.end_reason}` : '（当前）'}
                  </Text>
                </View>
              ))}
            </View>
          )}

          <View className='card'>
            <View className='card__title'>
              <Text>标签</Text>
            </View>
            {copy.tags.length === 0 && <Text className='muted'>还没有发放标签</Text>}
            {copy.tags.map((t) => (
              <View key={t.id} className='row'>
                <Text>
                  {TAG_KIND[t.kind]}
                  {t.epc ? ` ${t.epc}` : ''}
                </Text>
                <Text className='muted'>{t.status === 'ACTIVE' ? `有效 · ${fmt(t.bound_at)}` : `已撤销 · ${fmt(t.revoked_at ?? t.bound_at)}`}</Text>
              </View>
            ))}
          </View>

          <View className='card'>
            <View className='card__title'>
              <Text>位置历史</Text>
            </View>
            {copy.locations.length === 0 && <Text className='muted'>暂无</Text>}
            {copy.locations.map((l) => (
              <View key={`${l.location_id}-${l.from_at}`} className='row'>
                <Text>{l.location_code ?? l.location_type}</Text>
                <Text className='muted'>
                  {fmt(l.from_at)} 起{l.to_at ? ` 至 ${fmt(l.to_at)}` : '（当前）'}
                </Text>
              </View>
            ))}
          </View>
        </View>
      )}
      <Button size='mini' onClick={() => nav.backOr(ROUTES.staff.S05Games)}>
        返回
      </Button>
    </View>
  )
}
