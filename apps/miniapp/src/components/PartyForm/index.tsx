import { dictOptions } from '@boardgame/labels'
import { Image, Input, Picker, Switch, Text, View } from '@tarojs/components'
import { useMemo, useState } from 'react'
import { notify, toast } from '@/adapters'
import '@/components/ReservationForm/index.scss'
import { useT } from '@/i18n'
import { call, errorText } from '@/services/api'
import { players, query, type TitleBrief } from '@/services/games'
import { dayChip, dayOf, localToIso, minutesText, slotsOf } from '@/services/reserveTime'
import { type Party, type PartyIn, type RsvSettings } from '@/services/rsv'
import './index.scss'

interface Props {
  settings: RsvSettings
  busy?: boolean
  onSubmit: (v: PartyIn) => void
}

/** 发起拼团表单（S7b；S14c 定稿，整页）：玩什么、日期条、时段、时长、人数范围、经验要求、新手友好、一句话介绍；底部固定提交。 */
export default function PartyForm({ settings, busy, onSubmit }: Props) {
  const { t } = useT()
  const now = Date.now()
  const days = useMemo(
    () => Array.from({ length: settings.max_days_ahead + 1 }, (_, i) => dayOf(now, i)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [settings.max_days_ahead]
  )
  const durations = useMemo(() => {
    const out: number[] = []
    for (let m = settings.min_minutes; m <= settings.max_minutes; m += 30) out.push(m)
    return out
  }, [settings.min_minutes, settings.max_minutes])

  // 默认今天（定稿）；今天已没有可选时段时顺延到明天
  const [day, setDay] = useState(() => (slotsOf(days[0], now).some((s) => !s.past) ? days[0] : days[Math.min(1, days.length - 1)]))
  const [time, setTime] = useState(() => {
    const free = slotsOf(day ?? days[0], now).filter((s) => !s.past)
    return free.find((s) => s.time >= '19:00')?.time ?? free[0]?.time ?? '19:00'
  })
  const [minutes, setMinutes] = useState(settings.default_minutes)
  const [lo, setLo] = useState(4)
  const [hi, setHi] = useState(Math.min(6, settings.party_max_size))
  const [title, setTitle] = useState<TitleBrief>()
  const [picking, setPicking] = useState(false)
  const [q, setQ] = useState('')
  const [found, setFound] = useState<TitleBrief[]>()
  const [exp, setExp] = useState<Party['experience']>('ANY')
  const [beginner, setBeginner] = useState(false)
  const [intro, setIntro] = useState('')

  const durIndex = Math.max(0, durations.indexOf(minutes))
  const freeSlots = slotsOf(day, now).filter((s) => !s.past)
  const timeIndex = Math.max(0, freeSlots.findIndex((s) => s.time === time))
  const timeText = `${day === days[0] ? `${time >= '18:00' ? t('今晚') : t('今天')} ` : ''}${time}`

  const search = async () => {
    try {
      setFound(await call<TitleBrief[]>('/api/v1/gam/titles' + query({ q: q.trim() || undefined, limit: 8 })))
    } catch (e) {
      toast(errorText(e))
    }
  }

  const submit = async () => {
    if (busy) return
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

  const stepper = (label: string, sub: string, v: number, set: (n: number) => void, min: number, max: number) => (
    <View className='form-row'>
      <View>
        <Text>{label}</Text>
        {sub && <View className='muted'>{sub}</View>}
      </View>
      <View className='stepper'>
        <Text className='stepper__btn' onClick={() => set(Math.max(min, v - 1))}>
          −
        </Text>
        <Text className='stepper__value'>{v}</Text>
        <Text className='stepper__btn stepper__btn--plus' onClick={() => set(Math.min(max, v + 1))}>
          +
        </Text>
      </View>
    </View>
  )

  return (
    <View className='rsv-form rsv-form--page'>
      <View className='card'>
        <View className='party-form__game'>
          {title?.cover_url ? (
            <Image className='party-form__cover' src={title.cover_url} mode='aspectFill' />
          ) : (
            <View className='party-form__cover party-form__cover--empty'>{title ? title.name.slice(0, 1) : '?'}</View>
          )}
          <View className='party-form__game-body'>
            <Text className='muted'>{t('玩什么')}</Text>
            <Text className='party-form__game-name'>{title ? title.name : t('开放局 · 到店再定')}</Text>
            {title && (
              <Text className='muted'>
                {players(title)} · {t('{{n}} 分钟', { n: title.duration_min })} · {t('本店在架 {{n}} 盒', { n: title.available_count })}
              </Text>
            )}
          </View>
          <View className='btn btn--ghost btn--small' onClick={() => setPicking(!picking)}>
            {title ? t('换一个') : t('选桌游')}
          </View>
        </View>
        {picking && (
          <>
            <View className='row'>
              <Input className='field' style={{ flex: 1 }} placeholder={t('搜作品名')} value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={search} />
              <View className='btn btn--soft btn--small' onClick={search}>
                {t('搜索')}
              </View>
            </View>
            <View className='chips'>
              {title && (
                <Text className='chip' onClick={() => (setTitle(undefined), setPicking(false))}>
                  {t('不选，开放局')}
                </Text>
              )}
              {found?.length === 0 && <Text className='muted'>{t('没有找到')}</Text>}
              {found?.map((it) => (
                <Text key={it.id} className='chip' onClick={() => (setTitle(it), setFound(undefined), setPicking(false))}>
                  + {it.name}
                </Text>
              ))}
            </View>
          </>
        )}
        {!title && !picking && <Text className='muted'>{t('也可以不选桌游，发起“开放局”到店再定')}</Text>}
      </View>

      <View className='chips chips--scroll rsv-form__days'>
        {days.map((d, i) => {
          const c = dayChip(d, i)
          return (
            <View key={d} className={`rsv-form__day ${d === day ? 'rsv-form__day--on' : ''}`} onClick={() => {
                setDay(d)
                const free = slotsOf(d, now).filter((x) => !x.past)
                if (!free.some((x) => x.time === time) && free[0]) setTime(free[0].time)
              }}
            >
              <Text className='rsv-form__day-top'>{c.top}</Text>
              <Text className='rsv-form__day-num'>{c.bottom}</Text>
            </View>
          )
        })}
      </View>

      <View className='card rsv-form__fields'>
        {/* 开始时间（定稿）：一行选择器，只列当天还没过的半点时段 */}
        <Picker mode='selector' range={freeSlots.map((s) => s.time)} value={timeIndex} onChange={(e) => setTime(freeSlots[Number(e.detail.value)]?.time ?? time)}>
          <View className='form-row'>
            <Text>{t('开始时间')}</Text>
            <Text className='muted'>{freeSlots.length ? `${timeText} ›` : t('当天已没有可选时段')}</Text>
          </View>
        </Picker>
        <Picker mode='selector' range={durations.map(minutesText)} value={durIndex} onChange={(e) => setMinutes(durations[Number(e.detail.value)])}>
          <View className='form-row'>
            <Text>{t('时长')}</Text>
            <Text className='muted'>{minutesText(minutes)} ›</Text>
          </View>
        </Picker>
        {stepper(t('最少人数（含你）'), t('开始前不足会自动取消'), lo, (n) => (setLo(n), n > hi && setHi(n)), 2, settings.party_max_size)}
        {stepper(t('最多人数'), '', hi, (n) => (setHi(n), n < lo && setLo(n)), 2, settings.party_max_size)}
        <View className='form-row party-form__exp'>
          <Text>{t('经验要求')}</Text>
          <View className='chips'>
            {dictOptions<Party['experience']>('rsv.experience').map(({ value: k, label }) => (
              <Text key={k} className={`chip ${exp === k ? 'chip--on' : ''}`} onClick={() => setExp(k)}>
                {label}
              </Text>
            ))}
          </View>
        </View>
        <View className='form-row'>
          <Text>{t('新手友好')}</Text>
          <Switch checked={beginner} color='var(--color-success)' onChange={(e) => setBeginner(e.detail.value)} />
        </View>
      </View>

      <View className='card'>
        <Input placeholder={t('一句话介绍（公开显示，不要写联系方式）')} maxlength={64} value={intro} onInput={(e) => setIntro(e.detail.value)} />
        <View className='muted party-form__count'>{intro.length}/64</View>
      </View>

      <View className='bottom-bar party-form__bar'>
        <Text className='muted party-form__hint'>
          {t('开始前 {{n}} 分钟截止加入，届时不足最少人数自动取消；成团和取消会发消息提醒你', { n: settings.party_deadline_minutes })}
        </Text>
        <View className={`btn btn--primary ${busy ? 'btn--disabled' : ''}`} onClick={submit}>
          {busy ? t('提交中…') : t('发起拼团')}
        </View>
      </View>
    </View>
  )
}
