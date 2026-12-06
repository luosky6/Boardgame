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
    return (
      <View className='page'>
        <Text className='page__title'>
          {cur.title_name} · {cur.copy_code}
        </Text>
        <View className='card'>
          <View className='row'>
            <Text>货架</Text>
            <Text>{cur.shelf ?? '—'}</Text>
          </View>
          <View className='row'>
            <Text>原因</Text>
            <Text>
              {INSPECT_REASON[cur.reason]}（上次检查后用了 {cur.uses_at_create} 次）
            </Text>
          </View>
          <View className='row'>
            <Text>生成</Text>
            <Text>{fmt(cur.created_at)}</Text>
          </View>
          <View className='row' onClick={() => nav.to(`${ROUTES.staff.S06Copy}?id=${cur.copy_id}`)}>
            <Text>库存页</Text>
            <Text className='muted'>›</Text>
          </View>
        </View>
        <View className='card'>
          <Text className='card__title'>配件清单</Text>
          {cur.manifest.length === 0 && <Text className='muted'>这盒还没有配件清单，可以先在库存页填写；也可以直接按「完好」完成</Text>}
          {cur.manifest.map((i) => (
            <View key={i.name} className='row' onClick={() => result !== 'OK' && toggle(i.name)}>
              <Text>{i.name}</Text>
              <Text className={missing.includes(i.name) ? 'error' : 'muted'}>
                ×{i.qty}
                {missing.includes(i.name) ? ' 缺' : ''}
              </Text>
            </View>
          ))}
        </View>
        {cur.status === 'OPEN' && allowed && (
          <View className='card'>
            {!cancelling && (
              <View className='chips'>
                {RESULTS.map((r) => (
                  <Text key={r} className={result === r ? 'chip chip--on' : 'chip'} onClick={() => setResult(r)}>
                    {INSPECT_RESULT[r]}
                  </Text>
                ))}
              </View>
            )}
            {!cancelling && result !== 'OK' && cur.manifest.length > 0 && <Text className='muted'>点上面的配件标记缺了哪些</Text>}
            {(cancelling || result !== 'OK') && (
              <Input className='field' maxlength={cancelling ? 100 : 200} placeholder={cancelling ? '取消原因，例如刚检查过' : '说明（必填）'} value={note} onInput={(e) => setNote(e.detail.value)} />
            )}
            {!cancelling && result !== 'OK' && <Text className='muted'>提交后这盒会改为维修中，并开一条维修记录</Text>}
            <View className='actions'>
              <Button size='mini' onClick={() => (cancelling ? setCancelling(false) : setCur(undefined))}>
                返回
              </Button>
              {!cancelling && (
                <Button size='mini' onClick={() => (setCancelling(true), setNote(''))}>
                  取消任务
                </Button>
              )}
              <Button size='mini' type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={cancelling ? cancel : complete}>
                {cancelling ? '确认取消' : '完成检查'}
              </Button>
            </View>
          </View>
        )}
        {cur.status !== 'OPEN' && (
          <View className='card'>
            <Text>
              {cur.status === 'DONE' ? `检查结果：${INSPECT_RESULT[cur.result!]}` : '已取消'} · {fmt(cur.closed_at)}
            </Text>
            {cur.missing.length > 0 && <Text className='muted'>缺：{cur.missing.join('、')}</Text>}
            {cur.note && <Text className='muted'>{cur.note}</Text>}
            <Button size='mini' onClick={() => setCur(undefined)}>
              返回
            </Button>
          </View>
        )}
      </View>
    )
  }

  return (
    <View className='page'>
      <View className='tabs'>
        {(['OPEN', 'DONE'] as View_[]).map((v) => (
          <View key={v} className={`tabs__item${view === v ? ' tabs__item--active' : ''}`} onClick={() => setView(v)}>
            {v === 'OPEN' ? '待检查' : '最近完成'}
          </View>
        ))}
      </View>
      {list.length === 0 && <View className='card muted'>{view === 'OPEN' ? '没有待检查的桌游' : '还没有完成的检查'}</View>}
      {list.map((t) => (
        <View key={t.id} className='card' onClick={() => pick(t)}>
          <View className='row'>
            <Text className='card__title'>{t.title_name}</Text>
            <Text className='muted'>{t.copy_code}</Text>
          </View>
          <View className='row'>
            <Text className='muted'>
              {t.shelf ?? '无货架'} · {INSPECT_REASON[t.reason]}
            </Text>
            <Text className={t.result && t.result !== 'OK' ? 'error' : 'muted'}>{t.status === 'OPEN' ? fmt(t.created_at) : t.result ? INSPECT_RESULT[t.result] : '已取消'}</Text>
          </View>
        </View>
      ))}
    </View>
  )
}
