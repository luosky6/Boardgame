import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import { useSession } from '@/hooks/useSession'
import { usePageView } from '@/hooks/usePageView'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { INSPECT_REASON, INSPECT_RESULT, inspections, type Inspection, type InspectionResult } from '@/services/inspections'
import MessageBell from '@/components/MessageBell'

const fmt = (iso?: string | null) => (iso ? new Date(iso).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false, month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—')
const RESULTS: InspectionResult[] = ['OK', 'MISSING', 'DAMAGED']
type View_ = 'OPEN' | 'DONE'

/**
 * S-16 配件检查（S13c spec §3.2）：未完成任务（系统按使用次数或天数生成，或在 S-06 手动发起）和最近完成的。
 * 点开按配件清单清点；缺件、损坏必须写说明，后端送修并开维修记录。?id=<任务> 直接打开。
 */
export default function S16Inspections() {
  usePageView('S-16')
  const { params } = useRouter()
  const { session, can } = useSession({ staff: true })
  const [view, setView] = useState<View_>('OPEN')
  const [list, setList] = useState<Inspection[]>()
  const [cur, setCur] = useState<Inspection>()
  const [result, setResult] = useState<InspectionResult>('OK')
  const [missing, setMissing] = useState<string[]>([])
  const [note, setNote] = useState('')
  const [cancelling, setCancelling] = useState(false)
  const [busy, setBusy] = useState(false)
  const allowed = can('gam.copy.status')

  const load = () =>
    inspections
      .list(view)
      .then((l) => {
        setList(l)
        if (params.id && !cur) {
          const hit = l.find((t) => t.id === params.id)
          if (hit) pick(hit)
        }
      })
      .catch((e) => toast(errorText(e)))

  useDidShow(() => {
    if (session) load()
  })
  useEffect(() => {
    if (session) load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, view])

  const pick = (t: Inspection) => {
    setCur(t)
    setResult('OK')
    setMissing([])
    setNote('')
    setCancelling(false)
  }

  const run = async (fn: () => Promise<Inspection>, done: string) => {
    setBusy(true)
    try {
      await fn()
      toast(done)
      setCur(undefined)
      load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const complete = () => {
    if (!cur) return
    if (result !== 'OK' && !note.trim()) return toast('缺件或损坏请写说明')
    run(() => inspections.complete(cur.id, { result, note: note.trim() || null, missing: result === 'OK' ? [] : missing }), result === 'OK' ? '已完成' : '已完成，已送修')
  }
  const cancel = () => {
    if (!cur) return
    if (!note.trim()) return toast('请写取消原因')
    run(() => inspections.cancel(cur.id, note.trim()), '已取消')
  }

  if (!list) return <View className='page muted'>加载中…</View>

  if (cur) {
    const toggle = (n: string) => setMissing(missing.includes(n) ? missing.filter((x) => x !== n) : [...missing, n])
    const editing = cur.status === 'OPEN' && allowed
    return (
      <View className={`page ${editing ? 'page--with-bar' : ''}`}>
        <MessageBell />
        <View className='card bell-clear' style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <Text className='cover cover--lg'>{cur.title_name.slice(0, 1)}</Text>
          <View className='list__main'>
            <Text className='list__title'>
              {cur.title_name} · {cur.copy_code}
            </Text>
            <Text className='muted'>
              {INSPECT_REASON[cur.reason]}（上次检查后用了 {cur.uses_at_create} 次） · {cur.shelf ?? '无货架'}
            </Text>
            <View>
              <Text className={`tag ${cur.status === 'OPEN' ? 'tag--warning' : 'tag--success'}`}>
                {cur.status === 'OPEN' ? '待检查' : cur.status === 'DONE' ? INSPECT_RESULT[cur.result!] : '已取消'}
              </Text>
              <Text className='muted' onClick={() => nav.to(`${ROUTES.staff.S06Copy}?id=${cur.copy_id}`)}>
                {' '}
                库存页 ›
              </Text>
            </View>
          </View>
        </View>
        <View className='group'>
          <Text>配件清单{editing && result !== 'OK' ? ' · 点标记缺了哪些' : ''}</Text>
          <Text className='muted'>生成 {fmt(cur.created_at)}</Text>
        </View>
        <View className='list'>
          {cur.manifest.length === 0 && (
            <View className='list__row'>
              <Text className='muted'>这盒还没有配件清单，可以先在库存页填写；也可以直接按「完好」完成</Text>
            </View>
          )}
          {cur.manifest.map((i) => {
            const miss = missing.includes(i.name)
            return (
              <View key={i.name} className='list__row' onClick={() => editing && result !== 'OK' && toggle(i.name)}>
                <View className='list__main'>
                  <Text className='list__title'>{i.name}</Text>
                  <Text className='muted'>应有 {i.qty}</Text>
                </View>
                <Text className={`tag ${miss ? 'tag--danger' : 'tag--success'}`}>{miss ? '缺' : '齐'}</Text>
              </View>
            )
          })}
        </View>
        {editing && (
          <View className='card'>
            {!cancelling && (
              <View className='chips' style={{ marginTop: 0 }}>
                {RESULTS.map((r) => (
                  <Text key={r} className={result === r ? 'chip chip--on' : 'chip'} onClick={() => setResult(r)}>
                    {INSPECT_RESULT[r]}
                  </Text>
                ))}
              </View>
            )}
            {(cancelling || result !== 'OK') && (
              <Input
                className='field'
                maxlength={cancelling ? 100 : 200}
                placeholder={cancelling ? '取消原因，例如刚检查过' : '说明 · 缺件或损坏必填'}
                value={note}
                onInput={(e) => setNote(e.detail.value)}
              />
            )}
            {!cancelling && result !== 'OK' && <Text className='muted'>提交后这盒改为维修中，并开一条维修记录。</Text>}
          </View>
        )}
        {editing && (
          <View className='bottom-bar'>
            <Button onClick={() => (cancelling ? setCancelling(false) : setCur(undefined))}>返回</Button>
            {!cancelling && <Button onClick={() => (setCancelling(true), setNote(''))}>取消任务</Button>}
            <View style={{ flex: 1 }} />
            <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={cancelling ? cancel : complete}>
              {cancelling ? '确认取消' : '完成检查'}
            </Button>
          </View>
        )}
        {cur.status !== 'OPEN' && (
          <View className='card'>
            <Text>
              {cur.status === 'DONE' ? `检查结果：${INSPECT_RESULT[cur.result!]}` : '已取消'} · {fmt(cur.closed_at)}
            </Text>
            {cur.missing.length > 0 && <Text className='muted'>缺：{cur.missing.join('、')}</Text>}
            {cur.note && <Text className='muted'>{cur.note}</Text>}
          </View>
        )}
        {!editing && (
          <Text className='btn btn--ghost' onClick={() => setCur(undefined)}>
            返回
          </Text>
        )}
      </View>
    )
  }

  return (
    <View className='page'>
      <MessageBell />
      <Text className='page__title'>配件检查</Text>
      <View className='seg seg--dark'>
        {(['OPEN', 'DONE'] as View_[]).map((v) => (
          <Text key={v} className={`seg__item ${view === v ? 'seg__item--active' : ''}`} onClick={() => setView(v)}>
            {v === 'OPEN' ? '待检查' : '最近完成'}
          </Text>
        ))}
      </View>
      <View className='list'>
        {list.length === 0 && (
          <View className='list__row'>
            <Text className='muted'>{view === 'OPEN' ? '没有待检查的桌游' : '还没有完成的检查'}</Text>
          </View>
        )}
        {list.map((t) => (
          <View key={t.id} className='list__row' onClick={() => pick(t)}>
            <Text className='cover'>{t.title_name.slice(0, 1)}</Text>
            <View className='list__main'>
              <Text className='list__title'>
                {t.title_name} <Text className='muted'>{t.copy_code}</Text>
              </Text>
              <Text className='muted'>
                {t.shelf ?? '无货架'} · {INSPECT_REASON[t.reason]}
              </Text>
            </View>
            <Text className={`tag ${t.result && t.result !== 'OK' ? 'tag--danger' : t.status === 'OPEN' ? 'tag--warning' : 'tag--success'}`}>
              {t.status === 'OPEN' ? fmt(t.created_at) : t.result ? INSPECT_RESULT[t.result] : '已取消'}
            </Text>
          </View>
        ))}
      </View>
    </View>
  )
}
