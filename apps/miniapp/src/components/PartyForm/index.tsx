import { Button, Input, Picker, Switch, Text, View } from '@tarojs/components'
import { useMemo, useState } from 'react'
import { notify, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import { call, errorText } from '@/services/api'
import { query, type TitleBrief } from '@/services/games'
import { dayOf, localToIso, minutesText } from '@/services/reserveTime'
import { EXPERIENCE, type Party, type PartyIn, type RsvSettings } from '@/services/rsv'

interface Props {
  settings: RsvSettings
  busy?: boolean
  onSubmit: (v: PartyIn) => void
  onCancel: () => void
}

const WEEK = ['日', '一', '二', '三', '四', '五', '六']
const EXP_KEYS = Object.keys(EXPERIENCE) as Party['experience'][]

/** 发起拼团表单（C-10 拼团分页，S7b）：时间、时长、人数范围、桌游（可不选）、经验要求、新手友好、一句话介绍。 */
export default function PartyForm({ settings, busy, onSubmit, onCancel }: Props) {
  const now = Date.now()
  const days = useMemo(
    () =>
      Array.from({ length: settings.max_days_ahead + 1 }, (_, i) => {
        const day = dayOf(now, i)
        const w = new Date(`${day}T00:00:00Z`).getUTCDay()
        return { day, label: `${day.slice(5)} 周${WEEK[w]}${i === 0 ? '（今天）' : i === 1 ? '（明天）' : ''}` }
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [settings.max_days_ahead]
  )
  const durations = useMemo(() => {
    const out: number[] = []
    for (let m = settings.min_minutes; m <= settings.max_minutes; m += 30) out.push(m)
    return out
  }, [settings.min_minutes, settings.max_minutes])

  const [day, setDay] = useState(days[Math.min(1, days.length - 1)].day)
  const [time, setTime] = useState('19:00')
  const [minutes, setMinutes] = useState(settings.default_minutes)
  const [lo, setLo] = useState(4)
  const [hi, setHi] = useState(Math.min(6, settings.party_max_size))
  const [title, setTitle] = useState<{ id: string; name: string }>()
  const [q, setQ] = useState('')
  const [found, setFound] = useState<TitleBrief[]>()
  const [exp, setExp] = useState<Party['experience']>('ANY')
  const [beginner, setBeginner] = useState(false)
  const [intro, setIntro] = useState('')

  const dayIndex = Math.max(0, days.findIndex((d) => d.day === day))
  const durIndex = Math.max(0, durations.indexOf(minutes))

  const search = async () => {
    try {
      setFound(await call<TitleBrief[]>('/api/v1/gam/titles' + query({ q: q.trim() || undefined, limit: 8 })))
    } catch (e) {
      toast(errorText(e))
    }
  }

  const submit = async () => {
    // 成团、取消提醒走订阅消息：先请求授权（模拟实现直接同意；拒绝也照常发起）
    await notify.requestSubscribe(['PARTY_CONFIRMED', 'PARTY_CANCELLED']).catch(() => undefined)
    onSubmit({
      start_at: localToIso(day, time),
      minutes,
      min_size: lo,
      max_size: hi,
      title_id: title?.id ?? null,
      experience: exp,
      beginner_friendly: beginner,
      intro: intro.trim() || null
    })
  }

  const stepper = (label: string, v: number, set: (n: number) => void, min: number, max: number) => (
    <View className='row'>
      <Text>{label}</Text>
      <View className='row'>
        <Button size='mini' onClick={() => set(Math.max(min, v - 1))}>
          −
        </Button>
        <Text>{v}</Text>
        <Button size='mini' onClick={() => set(Math.min(max, v + 1))}>
          +
        </Button>
      </View>
    </View>
  )

  return (
    <View className='card'>
      <Picker mode='selector' range={days.map((d) => d.label)} value={dayIndex} onChange={(e) => setDay(days[Number(e.detail.value)].day)}>
        <View className='row'>
          <Text>日期</Text>
          <Text>{days[dayIndex].label} ›</Text>
        </View>
      </Picker>
      <Picker mode='time' value={time} onChange={(e) => setTime(String(e.detail.value))}>
        <View className='row'>
          <Text>开始时间</Text>
          <Text>{time} ›</Text>
        </View>
      </Picker>
      <Picker mode='selector' range={durations.map(minutesText)} value={durIndex} onChange={(e) => setMinutes(durations[Number(e.detail.value)])}>
        <View className='row'>
          <Text>时长</Text>
          <Text>{minutesText(minutes)} ›</Text>
        </View>
      </Picker>
      {stepper('最少人数（含你）', lo, (n) => (setLo(n), n > hi && setHi(n)), 2, settings.party_max_size)}
      {stepper('最多人数', hi, (n) => (setHi(n), n < lo && setLo(n)), 2, settings.party_max_size)}
      <View>
        <Text>桌游（可不选，开放式）</Text>
        {title ? (
          <View className='chips'>
            <Text className='chip chip--on' onClick={() => setTitle(undefined)}>
              {title.name} ×
            </Text>
          </View>
        ) : (
          <>
            <View className='row'>
              <Input className='field' style={{ flex: 1 }} placeholder='搜作品名' value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={search} />
              <Button size='mini' onClick={search}>
                搜索
              </Button>
            </View>
            {found && (
              <View className='chips'>
                {found.length === 0 && <Text className='muted'>没有找到</Text>}
                {found.map((t) => (
                  <Text key={t.id} className='chip' onClick={() => (setTitle({ id: t.id, name: t.name }), setFound(undefined))}>
                    + {t.name}
                  </Text>
                ))}
              </View>
            )}
          </>
        )}
      </View>
      <View className='chips'>
        {EXP_KEYS.map((k) => (
          <Text key={k} className={`chip ${exp === k ? 'chip--on' : ''}`} onClick={() => setExp(k)}>
            {EXPERIENCE[k]}
          </Text>
        ))}
      </View>
      <View className='row'>
        <Text>新手友好</Text>
        <Switch checked={beginner} onChange={(e) => setBeginner(e.detail.value)} />
      </View>
      <Input className='field' placeholder='一句话介绍（公开显示，不要写联系方式）' maxlength={64} value={intro} onInput={(e) => setIntro(e.detail.value)} />
      <Text className='muted'>开始前 {settings.party_deadline_minutes} 分钟截止加入；届时人数不足最少人数会自动取消。</Text>
      <View className='actions'>
        <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
          发起拼团
        </Button>
        <Button onClick={onCancel}>取消</Button>
      </View>
    </View>
  )
}
