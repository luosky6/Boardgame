import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useMemo, useState } from 'react'
import { scan, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import { call, errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { query, type TitleBrief } from '@/services/games'
import { dayOf, isoToLocal, localToIso, minutesText } from '@/services/reserveTime'
import type { Reservation, RsvSettings } from '@/services/rsv'

export interface FormValues {
  start_at: string
  minutes: number
  party_size: number
  wish_title_ids: string[]
  held_table_id?: string | null
  note?: string
  identity_code?: string
}

export interface TableChoice {
  id: string
  code: string
}

interface Props {
  settings: RsvSettings
  /** 店员代建 / 修改：可选桌位、备注；新建时可扫会员码关联顾客 */
  staff?: boolean
  tables?: TableChoice[]
  initial?: Reservation
  busy?: boolean
  submitText: string
  onSubmit: (v: FormValues) => void
  onCancel?: () => void
}

const WEEK = ['日', '一', '二', '三', '四', '五', '六']

/** 预约表单（C-10 顾客、S-10 店员共用）：日期、开始时间、时长、人数、想玩的桌游；店员另有桌位、备注、会员码。 */
export default function ReservationForm({ settings, staff, tables = [], initial, busy, submitText, onSubmit, onCancel }: Props) {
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

  const start = initial ? isoToLocal(initial.start_at) : undefined
  const [day, setDay] = useState(start?.day ?? days[0].day)
  const [time, setTime] = useState(start?.time ?? '19:00')
  const [minutes, setMinutes] = useState(initial?.minutes ?? settings.default_minutes)
  const [party, setParty] = useState(initial?.party_size ?? 4)
  const [wish, setWish] = useState<{ id: string; name: string }[]>(initial?.wish_titles ?? [])
  const [q, setQ] = useState('')
  const [found, setFound] = useState<TitleBrief[]>()
  const [table, setTable] = useState<string | null>(initial?.held_table_id ?? null)
  const [note, setNote] = useState(initial?.note ?? '')
  const [code, setCode] = useState<string>()

  const dayIndex = Math.max(0, days.findIndex((d) => d.day === day))
  const durIndex = Math.max(0, durations.indexOf(minutes))
  const tableOptions = [{ id: '', code: '不指定' }, ...tables]
  const tableIndex = Math.max(0, tableOptions.findIndex((t) => t.id === (table ?? '')))

  const search = async () => {
    try {
      setFound(await call<TitleBrief[]>('/api/v1/gam/titles' + query({ q: q.trim() || undefined, limit: 8 })))
    } catch (e) {
      toast(errorText(e))
    }
  }

  const add = (t: TitleBrief) => {
    if (wish.some((w) => w.id === t.id)) return
    if (wish.length >= 5) return toast('最多选 5 个')
    setWish([...wish, { id: t.id, name: t.name }])
  }

  const scanUser = async () => {
    const res = await scan.scan()
    if (res) setCode(res.value)
  }

  const submit = () =>
    onSubmit({
      start_at: localToIso(day, time),
      minutes,
      party_size: party,
      wish_title_ids: wish.map((w) => w.id),
      ...(staff ? { held_table_id: table, note: note.trim(), identity_code: code } : {})
    })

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
      <View className='row'>
        <Text>人数</Text>
        <View className='row'>
          <Button size='mini' onClick={() => setParty(Math.max(1, party - 1))}>
            −
          </Button>
          <Text>{party}</Text>
          <Button size='mini' onClick={() => setParty(Math.min(settings.max_party_size, party + 1))}>
            +
          </Button>
        </View>
      </View>
      <View>
        <Text>想玩的桌游（可选，最多 5 个）</Text>
        <View className='chips'>
          {wish.map((w) => (
            <Text key={w.id} className='chip chip--on' onClick={() => setWish(wish.filter((x) => x.id !== w.id))}>
              {w.name} ×
            </Text>
          ))}
        </View>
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
              <Text key={t.id} className='chip' onClick={() => add(t)}>
                + {t.name}
              </Text>
            ))}
          </View>
        )}
      </View>
      {staff && (
        <>
          <Picker mode='selector' range={tableOptions.map((t) => t.code)} value={tableIndex} onChange={(e) => setTable(tableOptions[Number(e.detail.value)].id || null)}>
            <View className='row'>
              <Text>预留桌位</Text>
              <Text>{tableOptions[tableIndex].code} ›</Text>
            </View>
          </Picker>
          <Input className='field' placeholder='备注（最多 64 字，不要写电话等个人资料）' maxlength={64} value={note} onInput={(e) => setNote(e.detail.value)} />
          {!initial && (
            <View className='row'>
              <Text className='muted'>{code ? '已扫会员码，将关联该顾客' : '可扫顾客会员码关联（可选）'}</Text>
              <Button size='mini' onClick={code ? () => setCode(undefined) : scanUser}>
                {code ? '清除' : '扫会员码'}
              </Button>
            </View>
          )}
        </>
      )}
      {!staff && !initial && settings.deposit_fen > 0 && (
        <Text className='muted'>需付押金 {yuan(settings.deposit_fen)}；到店后原路退回，开始前 {settings.deposit_refund_hours} 小时内取消或未到店不退。</Text>
      )}
      <View className='actions'>
        <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
          {submitText}
        </Button>
        {onCancel && <Button onClick={onCancel}>取消</Button>}
      </View>
    </View>
  )
}
