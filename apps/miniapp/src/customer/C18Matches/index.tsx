import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { confirm, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import TitlePicker, { type PickedTitle } from '@/components/TitlePicker'
import { usePageView } from '@/hooks/usePageView'
import { errorText } from '@/services/api'
import { matches, RESULT, type Match, type MatchOptions, type MatchResult, type MyMatches } from '@/services/matches'

const RESULTS: MatchResult[] = ['WIN', 'LOSE', 'DRAW', 'NONE']
const int = (s: string) => (s.trim() === '' ? null : Number.parseInt(s, 10))

/**
 * C-18 我的对局（S13c spec §2）：自愿记一局，只在个人页面展示，仅作参考。
 * 在桌时可以选本桌桌游和同桌顾客；别人记到我的对局不显示记录人。
 */
export default function C18Matches() {
  usePageView('C-18')
  const [data, setData] = useState<MyMatches>()
  const [opts, setOpts] = useState<MatchOptions>()
  const [open, setOpen] = useState(false)
  const [title, setTitle] = useState<PickedTitle>()
  const [players, setPlayers] = useState('')
  const [result, setResult] = useState<MatchResult>('NONE')
  const [score, setScore] = useState('')
  const [minutes, setMinutes] = useState('')
  const [note, setNote] = useState('')
  const [mates, setMates] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [edit, setEdit] = useState<{ id: string; result: MatchResult; score: string }>()

  const load = () =>
    matches
      .mine()
      .then(setData)
      .catch((e) => toast(errorText(e)))

  useDidShow(() => {
    load()
    matches
      .options()
      .then(setOpts)
      .catch(() => undefined)
  })

  const startNew = () => {
    const first = opts?.titles[0]
    setTitle(first ? { id: first.title_id, name: first.name } : undefined)
    setPlayers(opts?.at_table ? String(Math.max(2, (opts.mates.length || 0) + 1)) : '2')
    setResult('NONE')
    setScore('')
    setMinutes('')
    setNote('')
    setMates([])
    setOpen(true)
  }

  const submit = async () => {
    const n = int(players)
    if (!title) return toast('请选择桌游')
    if (!n || n < 1 || n > 20) return toast('人数 1~20')
    if (mates.length + 1 > n) return toast('一起玩的人比人数多')
    setBusy(true)
    try {
      await matches.record({
        title_id: title.id,
        players: n,
        duration_minutes: int(minutes),
        result,
        score: int(score),
        note: note.trim() || null,
        mates
      })
      toast('已记录')
      setOpen(false)
      load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const saveMine = async () => {
    if (!edit) return
    try {
      await matches.setMine(edit.id, { result: edit.result, score: int(edit.score) })
      setEdit(undefined)
      load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  const leave = async (m: Match) => {
    const ok = await confirm(m.recorded_by_me ? '删除这局' : '不是我', m.recorded_by_me ? '删除后所有人都看不到这局。' : '把自己从这局里移出？')
    if (!ok) return
    try {
      await matches.leave(m.id)
      load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  if (!data) return <View className='page muted'>加载中…</View>
  const st = data.stats
  const toggleMate = (id: string) => setMates(mates.includes(id) ? mates.filter((x) => x !== id) : [...mates, id])

  return (
    <View className='page'>
      <Text className='page__title'>我的对局</Text>
      <View className='page__hint'>自己记着玩，仅作参考，不影响任何费用和统计</View>

      <View className='card'>
        <View className='row'>
          <Text>总局数</Text>
          <Text>{st.total}</Text>
        </View>
        <View className='row'>
          <Text>胜率</Text>
          <Text>{st.win_rate == null ? '—' : `${Math.round(st.win_rate * 100)}%（${st.wins}/${st.decided} 局记了胜负）`}</Text>
        </View>
        {st.top_titles.length > 0 && (
          <View className='chips'>
            {st.top_titles.map((t) => (
              <Text key={t.title_id} className='chip chip--tag'>
                {t.name} {t.matches} 局
              </Text>
            ))}
          </View>
        )}
      </View>

      {!open && (
        <Button type='primary' onClick={startNew}>
          记一局
        </Button>
      )}
      {open && (
        <View className='card'>
          <Text className='card__title'>记一局</Text>
          <Text className='muted'>桌游</Text>
          {!title && opts && opts.titles.length > 0 && (
            <View className='chips'>
              {opts.titles.map((t) => (
                <Text key={t.title_id} className='chip' onClick={() => setTitle({ id: t.title_id, name: t.name })}>
                  本桌 · {t.name}
                </Text>
              ))}
            </View>
          )}
          <TitlePicker value={title} onChange={setTitle} />
          <View className='row'>
            <Text>人数</Text>
            <Input className='field' type='number' style={{ width: '120px' }} value={players} onInput={(e) => setPlayers(e.detail.value)} />
          </View>
          <Text className='muted'>我的结果</Text>
          <View className='chips'>
            {RESULTS.map((r) => (
              <Text key={r} className={result === r ? 'chip chip--on' : 'chip'} onClick={() => setResult(r)}>
                {RESULT[r]}
              </Text>
            ))}
          </View>
          <View className='row'>
            <Text>我的得分</Text>
            <Input className='field' type='number' style={{ width: '120px' }} placeholder='选填' value={score} onInput={(e) => setScore(e.detail.value)} />
          </View>
          <View className='row'>
            <Text>时长（分钟）</Text>
            <Input className='field' type='number' style={{ width: '120px' }} placeholder='选填' value={minutes} onInput={(e) => setMinutes(e.detail.value)} />
          </View>
          <Input className='field' placeholder='备注（选填，只有自己看得到）' maxlength={100} value={note} onInput={(e) => setNote(e.detail.value)} />
          <Text className='muted'>一起玩的人</Text>
          {opts?.at_table ? (
            <View className='chips'>
              {opts.mates.length === 0 && <Text className='muted'>本桌没有其他登录的顾客</Text>}
              {opts.mates.map((m) => (
                <Text key={m.user_id} className={mates.includes(m.user_id) ? 'chip chip--on' : 'chip'} onClick={() => toggleMate(m.user_id)}>
                  {m.display}
                </Text>
              ))}
            </View>
          ) : (
            <Text className='muted'>在桌时可以选同桌的顾客</Text>
          )}
          <View className='actions'>
            <Button size='mini' onClick={() => setOpen(false)}>
              取消
            </Button>
            <Button size='mini' type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
              保存
            </Button>
          </View>
        </View>
      )}

      {data.items.length === 0 && <View className='card muted'>还没有对局记录</View>}
      {data.items.map((m) => (
        <View key={m.id} className='card'>
          <View className='row'>
            <Text className='card__title'>{m.title_name}</Text>
            <Text className='muted'>
              {m.business_day} · {m.players} 人{m.duration_minutes ? ` · ${m.duration_minutes} 分钟` : ''}
            </Text>
          </View>
          <View className='row'>
            <Text>
              我：{RESULT[m.my_result]}
              {m.my_score != null ? ` · ${m.my_score} 分` : ''}
            </Text>
            <Text className='muted'>{m.recorded_by_me ? '我记的' : '由同桌顾客记录'}</Text>
          </View>
          {m.mates.length > 0 && <Text className='muted'>一起玩：{m.mates.join('、')}</Text>}
          {m.note && <Text className='muted'>备注：{m.note}</Text>}
          {edit?.id === m.id ? (
            <View>
              <View className='chips'>
                {RESULTS.map((r) => (
                  <Text key={r} className={edit.result === r ? 'chip chip--on' : 'chip'} onClick={() => setEdit({ ...edit, result: r })}>
                    {RESULT[r]}
                  </Text>
                ))}
              </View>
              <Input className='field' type='number' placeholder='得分（选填）' value={edit.score} onInput={(e) => setEdit({ ...edit, score: e.detail.value })} />
              <View className='actions'>
                <Button size='mini' onClick={() => setEdit(undefined)}>
                  取消
                </Button>
                <Button size='mini' type='primary' onClick={saveMine}>
                  保存
                </Button>
              </View>
            </View>
          ) : (
            <View className='actions'>
              <Button size='mini' onClick={() => setEdit({ id: m.id, result: m.my_result, score: m.my_score == null ? '' : String(m.my_score) })}>
                改我的结果
              </Button>
              <Button size='mini' onClick={() => leave(m)}>
                {m.recorded_by_me ? '删除' : '不是我'}
              </Button>
            </View>
          )}
        </View>
      ))}
    </View>
  )
}
