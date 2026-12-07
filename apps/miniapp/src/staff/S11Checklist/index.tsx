import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { nav, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { CHECKLIST_KIND, ops, type ChecklistToday } from '@/services/ops'
import { clockText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'

/**
 * S-11 每日检查（S8b spec §3）：今天的开店、日常、闭店清单，逐项勾选、可写备注。
 * 第一次勾选时后端快照条目文字，当天改模板不影响已开始的清单。
 */
export default function S11Checklist() {
  usePageView('S-11')
  useSession({ staff: true })
  const [lists, setLists] = useState<ChecklistToday[]>([])
  const [loaded, setLoaded] = useState(false)
  const [noteFor, setNoteFor] = useState<string>()
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [pick, setPick] = useState<string>()

  const load = useCallback(async () => {
    try {
      setLists(await ops.checklists())
    } catch (e) {
      toast(errorText(e))
    } finally {
      setLoaded(true)
    }
  }, [])
  useDidShow(load)

  const save = async (c: ChecklistToday, key: string, done: boolean, text?: string | null) => {
    setBusy(true)
    try {
      const out = await ops.check(c.template_id, key, done, text)
      setLists((ls) => ls.map((l) => (l.template_id === out.template_id ? out : l)))
      setNoteFor(undefined)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const cur = lists.find((l) => l.template_id === pick) ?? lists[0]
  const today = new Date().toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric' })
  return (
    <View className='page'>
      <MessageBell />
      <View className='head' style={{ marginBottom: '12px' }}>
        <Text className='page__title'>每日检查</Text>
        <Text className='muted'>{today}</Text>
      </View>
      {loaded && lists.length === 0 && (
        <View className='card center muted'>
          <Text>还没有检查清单，请店长在后台「模板」里添加</Text>
        </View>
      )}
      {lists.length > 0 && (
        <View className='ck-tabs'>
          {lists.map((c) => {
            const full = c.done_count === c.items.length
            return (
              <View
                key={c.template_id}
                className={`ck-tab ${cur?.template_id === c.template_id ? 'ck-tab--on' : ''}`}
                onClick={() => setPick(c.template_id)}
              >
                <Text className='muted'>{CHECKLIST_KIND[c.kind]}</Text>
                <Text className={`ck-tab__v ${full ? 'ck-tab__v--done' : ''}`}>
                  {c.done_count} / {c.items.length}
                </Text>
                <View className='progress'>
                  <View
                    className={`progress__bar ${full ? 'progress__bar--done' : ''}`}
                    style={{ width: `${c.items.length ? (c.done_count / c.items.length) * 100 : 0}%` }}
                  />
                </View>
              </View>
            )
          })}
        </View>
      )}
      {cur && (
        <>
          <View className='group'>
            <Text>
              {CHECKLIST_KIND[cur.kind]} · {cur.name}
            </Text>
          </View>
          <View className='list'>
            {cur.items.map((i) => {
              const id = `${cur.template_id}:${i.key}`
              return (
                <View key={i.key} className='list__row' style={{ flexWrap: 'wrap' }}>
                  <Text className={`check ${i.done ? 'check--on' : ''}`} onClick={() => !busy && save(cur, i.key, !i.done, i.note)}>
                    {i.done ? '✓' : ''}
                  </Text>
                  <View className='list__main' onClick={() => !busy && save(cur, i.key, !i.done, i.note)}>
                    <Text className={i.done ? 'list__title--done' : ''}>{i.text}</Text>
                    {i.note && <Text className='ck-note'>备注：{i.note}</Text>}
                  </View>
                  <View className='list__side'>
                    {i.done && i.staff_name && (
                      <Text className='muted'>
                        {i.staff_name} {i.updated_at ? clockText(i.updated_at) : ''}
                      </Text>
                    )}
                    <Text className='muted' onClick={() => (setNoteFor(id), setNote(i.note ?? ''))}>
                      备注
                    </Text>
                  </View>
                  {noteFor === id && (
                    <View className='row' style={{ width: '100%' }}>
                      <Input
                        className='field'
                        style={{ flex: 1 }}
                        placeholder='备注（最多 100 字）'
                        maxlength={100}
                        value={note}
                        onInput={(e) => setNote(e.detail.value)}
                      />
                      <Button size='mini' type='primary' disabled={busy || undefined} onClick={() => save(cur, i.key, i.done, note.trim())}>
                        保存
                      </Button>
                    </View>
                  )}
                </View>
              )
            })}
          </View>
          <View className='note'>每项第一次勾选时记录当时的条目文字；当天店长改模板不影响已开始的清单。</View>
        </>
      )}
      <Text className='btn btn--ghost' style={{ marginTop: '12px' }} onClick={() => nav.backOr(ROUTES.staff.S09More)}>
        返回
      </Text>
    </View>
  )
}
