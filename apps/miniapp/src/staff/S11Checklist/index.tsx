import { Button, Checkbox, Input, Text, View } from '@tarojs/components'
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

  return (
    <View className='page'>
      <Text className='page__title'>每日检查</Text>
      {loaded && lists.length === 0 && (
        <View className='card center muted'>
          <Text>还没有检查清单，请店长在后台「模板」里添加</Text>
        </View>
      )}
      {lists.map((c) => (
        <View key={c.template_id} className='card'>
          <View className='row'>
            <Text className='card__title'>
              {CHECKLIST_KIND[c.kind]} · {c.name}
            </Text>
            <Text className={c.done_count === c.items.length ? 'muted' : 'error'}>
              {c.done_count}/{c.items.length}
            </Text>
          </View>
          {c.items.map((i) => {
            const id = `${c.template_id}:${i.key}`
            return (
              <View key={i.key}>
                <View className='row'>
                  <View style={{ display: 'flex', alignItems: 'center', flex: 1 }} onClick={() => !busy && save(c, i.key, !i.done, i.note)}>
                    <Checkbox value={i.key} checked={i.done} />
                    <Text className={i.done ? 'muted' : ''}>{i.text}</Text>
                  </View>
                  <Text className='muted' onClick={() => (setNoteFor(id), setNote(i.note ?? ''))}>
                    备注
                  </Text>
                </View>
                {(i.staff_name || i.note) && (
                  <View className='muted'>
                    {[i.done && i.staff_name ? `${i.staff_name} ${i.updated_at ? clockText(i.updated_at) : ''}` : '', i.note ?? ''].filter(Boolean).join(' · ')}
                  </View>
                )}
                {noteFor === id && (
                  <View className='row'>
                    <Input
                      className='field'
                      style={{ flex: 1 }}
                      placeholder='备注（最多 100 字）'
                      maxlength={100}
                      value={note}
                      onInput={(e) => setNote(e.detail.value)}
                    />
                    <Button size='mini' type='primary' disabled={busy || undefined} onClick={() => save(c, i.key, i.done, note.trim())}>
                      保存
                    </Button>
                  </View>
                )}
              </View>
            )
          })}
        </View>
      ))}
      <View className='actions'>
        <Button onClick={() => nav.backOr(ROUTES.staff.S09More)}>返回</Button>
      </View>
    </View>
  )
}
