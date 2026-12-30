import { Input, Picker, Text, View } from '@tarojs/components'
import { useEffect, useMemo, useState } from 'react'
import { scan, toast } from '@/adapters'
import { useT } from '@/i18n'
import { call, errorText } from '@/services/api'
import { storeInfo } from '@/services/businessDay'
import { yuan } from '@/services/money'
import { query, type TitleBrief } from '@/services/games'
import { canStart, dayChip, dayOf, isoToLocal, localToIso, minutesText, reservationRanges, reservationSlots } from '@/services/reserveTime'
import type { Reservation, RsvSettings } from '@/services/rsv'
import './index.scss'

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
  /** 整页模式（S14c 新建预约页）：提交按钮放在页面底部固定条，带时间人数摘要 */
  page?: boolean
  /** 新建时的预填（S27b 门店助手"去预约"卡片）；只预填，用户仍可改 */
  preset?: { day?: string; time?: string; party?: number }
}

/** 预约表单（C-10 顾客、S-10 店员共用；S14c 定稿）：日期条、时段格、时长、人数、想玩的桌游；店员另有桌位、备注、会员码。 */
export default function ReservationForm({ settings, staff, tables = [], initial, busy, submitText, onSubmit, onCancel, page, preset }: Props) {
  const { t } = useT()
  const [store, setStore] = useState<Awaited<ReturnType<typeof storeInfo>>>()
  const [loadError, setLoadError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let alive = true
    setLoadError('')
    storeInfo().then(
      (value) => alive && setStore(value),
      (e) => alive && setLoadError(errorText(e))
    )
    return () => { alive = false }
  }, [attempt])

  const now = Date.now()
  const days = Array.from({ length: settings.max_days_ahead + 1 }, (_, i) => dayOf(now, i))
  const durations = useMemo(() => {
    const out: number[] = []
    for (let m = settings.min_minutes; m <= settings.max_minutes; m += 30) out.push(m)
    return out
  }, [settings.min_minutes, settings.max_minutes])

  const start = initial ? isoToLocal(initial.start_at) : undefined
  const [day, setDay] = useState(start?.day ?? (preset?.day && days.includes(preset.day) ? preset.day : days[0]))
  const [time, setTime] = useState(start?.time ?? preset?.time ?? '19:00')
  const [minutes, setMinutes] = useState(initial?.minutes ?? settings.default_minutes)
  const [party, setParty] = useState(initial?.party_size ?? preset?.party ?? 4)
  const [wish, setWish] = useState<{ id: string; name: string }[]>(initial?.wish_titles ?? [])
  const [q, setQ] = useState('')
  const [found, setFound] = useState<TitleBrief[]>()
  const [table, setTable] = useState<string | null>(initial?.held_table_id ?? null)
  const [note, setNote] = useState(initial?.note ?? '')
  const [code, setCode] = useState<string>()

  const ranges = store ? reservationRanges(store, day, minutes, now, settings.max_days_ahead) : []
  const slots = reservationSlots(ranges)
  // 修改人数或备注时可以保留已经开始的预约。只有改动时段才按当前营业时间重新校验。
  const unchanged = initial && start?.day === day && start.time === time && initial.minutes === minutes
  const valid = unchanged || canStart(ranges, time)
  useEffect(() => {
    if (store && time && !valid) setTime('')
  }, [store, time, valid])

  const durIndex = Math.max(0, durations.indexOf(minutes))
  const tableOptions = [{ id: '', code: t('不指定') }, ...tables]
  const tableIndex = Math.max(0, tableOptions.findIndex((o) => o.id === (table ?? '')))
  const dayIdx = days.indexOf(day)
  const end = valid ? isoToLocal(new Date(Date.parse(localToIso(day, time)) + minutes * 60000).toISOString()) : null
  const summary = end
    ? `${dayIdx < 0 ? day : dayChip(day, dayIdx).top} ${time} – ${end.day === day ? end.time : t('次日 {{time}}', { time: end.time })} · ${t('{{count}} 人', { count: party })}`
    : t('请选择开始时间')

  const search = async () => {
    try {
      setFound(await call<TitleBrief[]>('/api/v1/gam/titles' + query({ q: q.trim() || undefined, limit: 8 })))
    } catch (e) {
      toast(errorText(e))
    }
  }

  const add = (it: TitleBrief) => {
    if (wish.some((w) => w.id === it.id)) return
    if (wish.length >= settings.wish_max) return toast(t('最多选 {{n}} 个', { n: settings.wish_max }))
    setWish([...wish, { id: it.id, name: it.name }])
  }

  const scanUser = async () => {
    const res = await scan.scan()
    if (res) setCode(res.value)
  }

  const submit = () => {
    if (busy) return
    if (!unchanged && (!store || !canStart(reservationRanges(store, day, minutes, Date.now(), settings.max_days_ahead), time))) {
      setTime('')
      return toast(t('请选择开始时间'))
    }
    onSubmit({
      start_at: unchanged ? initial.start_at : localToIso(day, time),
      minutes,
      party_size: party,
      wish_title_ids: wish.map((w) => w.id),
      ...(staff ? { held_table_id: table, note: note.trim(), identity_code: code } : {})
    })
  }

  const submitBtn = (
    <View className={`btn btn--primary ${busy || !valid ? 'btn--disabled' : ''}`} onClick={submit}>
      {busy ? t('提交中…') : submitText}
    </View>
  )

  return (
    <View className={`rsv-form ${page ? 'rsv-form--page' : ''}`}>
      <View className='chips chips--scroll rsv-form__days'>
        {days.map((d, i) => {
          const c = dayChip(d, i)
          return (
            <View key={d} className={`rsv-form__day ${d === day ? 'rsv-form__day--on' : ''}`} onClick={() => setDay(d)}>
              <Text className='rsv-form__day-top'>{c.top}</Text>
              <Text className='rsv-form__day-num'>{c.bottom}</Text>
            </View>
          )
        })}
      </View>

      <View className='card'>
        <View className='row'>
          <Text className='muted rsv-form__label'>{t('开始时间')}</Text>
          {!staff && <Text className='muted'>{t('店员会按人数安排桌位。')}</Text>}
        </View>
        {loadError && (
          <View className='row'>
            <Text className='error'>{loadError}</Text>
            <View className='btn btn--soft btn--small' onClick={() => setAttempt((n) => n + 1)}>{t('刷新')}</View>
          </View>
        )}
        {!store && !loadError && <Text className='muted'>{t('加载中…')}</Text>}
        {store && !slots.length && <View className='muted'>{t('当天没有可选时段，请换一天或缩短时长。')}</View>}
        {store && slots.length > 0 && (
          <View className='rsv-form__slots'>
            {slots.map((slot) => (
              <Text key={slot} className={`rsv-form__slot ${slot === time ? 'rsv-form__slot--on' : ''}`} onClick={() => setTime(slot)}>
                {slot}
              </Text>
            ))}
          </View>
        )}
        {ranges.map((r) => (
          <Picker key={r.start} mode='time' start={r.start} end={r.end} value={canStart([r], time) ? time : r.start} onChange={(e) => setTime(String(e.detail.value))}>
            <Text className='rsv-form__other muted'>{t('其他时间：{{time}}', { time: `${r.start} – ${r.end}` })} ›</Text>
          </Picker>
        ))}
        {store && valid && !slots.includes(time) && <Text>{time}</Text>}
        {store && !valid && !!slots.length && <Text className='muted'>{t('请选择开始时间')}</Text>}
      </View>

      <View className='card rsv-form__fields'>
        <Picker mode='selector' range={durations.map(minutesText)} value={durIndex} onChange={(e) => setMinutes(durations[Number(e.detail.value)])}>
          <View className='form-row'>
            <Text>{t('时长')}</Text>
            <Text className='muted rsv-form__dur'>{minutesText(minutes)} ›</Text>
          </View>
        </Picker>
        <View className='form-row'>
          <View>
            <Text>{t('人数')}</Text>
            {!staff && <View className='muted'>{t('到店人数，可在前台修改')}</View>}
          </View>
          <View className='stepper'>
            <Text className='stepper__btn' onClick={() => setParty(Math.max(1, party - 1))}>
              −
            </Text>
            <Text className='stepper__value'>{party}</Text>
            <Text className='stepper__btn stepper__btn--plus' onClick={() => setParty(Math.min(settings.max_party_size, party + 1))}>
              +
            </Text>
          </View>
        </View>
        <View className='rsv-form__wish'>
          <Text>
            {t('想玩的桌游')} <Text className='muted'>{t('可选，最多 {{n}} 个', { n: settings.wish_max })}</Text>
          </Text>
          <View className='chips'>
            {wish.map((w) => (
              <Text key={w.id} className='chip chip--on' onClick={() => setWish(wish.filter((x) => x.id !== w.id))}>
                {w.name} ×
              </Text>
            ))}
          </View>
          <View className='row'>
            <Input className='field' style={{ flex: 1 }} placeholder={t('搜作品名')} value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={search} />
            <View className='btn btn--soft btn--small' onClick={search}>
              {t('搜索')}
            </View>
          </View>
          {found && (
            <View className='chips'>
              {found.length === 0 && <Text className='muted'>{t('没有找到')}</Text>}
              {found.map((it) => (
                <Text key={it.id} className='chip' onClick={() => add(it)}>
                  + {it.name}
                </Text>
              ))}
            </View>
          )}
        </View>
        {staff && (
          <>
            <Picker mode='selector' range={tableOptions.map((o) => o.code)} value={tableIndex} onChange={(e) => setTable(tableOptions[Number(e.detail.value)].id || null)}>
              <View className='form-row'>
                <Text>{t('预留桌位')}</Text>
                <Text className='muted'>{tableOptions[tableIndex].code} ›</Text>
              </View>
            </Picker>
            <Input className='field' placeholder={t('备注（最多 64 字，不要写电话等个人资料）')} maxlength={64} value={note} onInput={(e) => setNote(e.detail.value)} />
            {!initial && (
              <View className='form-row'>
                <Text className='muted'>{code ? t('已扫会员码，将关联该顾客') : t('可扫顾客会员码关联（可选）')}</Text>
                <View className='btn btn--soft btn--small' onClick={code ? () => setCode(undefined) : scanUser}>
                  {code ? t('清除') : t('扫会员码')}
                </View>
              </View>
            )}
          </>
        )}
      </View>

      {!staff && !initial && (
        <View className='note note--warn'>
          <Text>
            {settings.deposit_fen > 0
              ? t('需付押金 {{amount}}；到店后原路退回，开始前 {{hours}} 小时内取消或未到店不退。', { amount: yuan(settings.deposit_fen), hours: settings.deposit_refund_hours })
              : t('不收押金。')}
          </Text>
        </View>
      )}

      {page ? (
        <View className='bottom-bar'>
          <View className='rsv-form__sum'>
            <Text className='muted'>{summary}</Text>
            <Text className='rsv-form__sum-main'>{t('想玩 {{n}} 款', { n: wish.length })}</Text>
          </View>
          {submitBtn}
        </View>
      ) : (
        <View className='actions'>
          {submitBtn}
          {onCancel && (
            <View className='btn btn--ghost' onClick={onCancel}>
              {t('取消')}
            </View>
          )}
        </View>
      )}
    </View>
  )
}
