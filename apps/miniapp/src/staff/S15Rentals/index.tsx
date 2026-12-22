import { dictTag } from '@/services/dicts'
import { dictLabel, dictOptions } from '@boardgame/labels'
import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { confirm, nav, scan, toast } from '@/adapters'
import { fmtDateTime, tt, useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { scanAndOpen } from '@/services/scanOpen'
import { usePageView } from '@/hooks/usePageView'
import { ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import type { CopyDetail } from '@/services/games'
import { yuan, yuanToFen } from '@/services/money'
import { depositText, isOpen, rentals, type Condition, type Rental, type RentalQuote, type RentalSettings } from '@/services/rentals'
import './index.scss'

const fmt = (iso?: string | null) => (iso ? fmtDateTime(iso) : '—')

type Panel = 'return' | 'extend' | 'cancel' | 'lost'

/**
 * S-15 租借管理（S12b spec §4.6）：未结束的租借（逾期在前）、最近归还；租出、收押金、取消、延期、归还验收、丢失。
 * ?id=<租借>：从异常中心（租借逾期）进入。
 * ?copy=<库存>：从 S-06 进入，租出这盒（扫顾客身份码，扫码只识别身份）或打开它未结束的租借。
 * 金额全部由后端计算，这里只显示试算和提交。
 */
export default function S15Rentals() {
  usePageView('S-15')
  const { t } = useT()
  const { params } = useRouter()
  const { session, can } = useSession({ staff: true })
  const [view, setView] = useState<'open' | 'recent'>('open')
  const [list, setList] = useState<Rental[]>()
  const [cfg, setCfg] = useState<RentalSettings>()
  const [copy, setCopy] = useState<CopyDetail>()
  const [code, setCode] = useState('')
  const [days, setDays] = useState('')
  const [note, setNote] = useState('')
  const [cur, setCur] = useState<Rental>()
  const [panel, setPanel] = useState<Panel>()
  const [quote, setQuote] = useState<RentalQuote>()
  const [cond, setCond] = useState<Condition>('OK')
  const [text, setText] = useState('')
  const [money, setMoney] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () =>
    rentals
      .list(view)
      .then(setList)
      .catch((e) => toast(errorText(e)))

  const loadCopy = async () => {
    if (!params.copy) return
    try {
      const c = await call<CopyDetail>(`/api/v1/gam/copies/${params.copy}`)
      setCopy(c)
      if (c.status === 'RENTED') {
        const [open] = await rentals.list('open', c.id)
        if (open) openRental(open)
      }
    } catch (e) {
      toast(errorText(e))
    }
  }

  useDidShow(() => {
    if (session) load()
  })
  useEffect(() => {
    if (!session) return
    load()
    rentals
      .settings()
      .then((s) => {
        setCfg(s)
        setDays(String(s.default_days))
      })
      .catch(() => undefined)
    loadCopy()
    if (params.id) rentals.get(params.id).then(setCur).catch((e) => toast(errorText(e)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, view])

  // then：列表卡片上的「归还验收 / 延期 / 取消」直接打开详情里对应的面板
  const openRental = async (r: Rental, then?: Panel) => {
    setPanel(then)
    setText('')
    setMoney('')
    setCond('OK')
    setQuote(undefined)
    try {
      setCur(await rentals.get(r.id))
      if (then === 'return') setQuote(await rentals.quote(r.id))
    } catch (e) {
      toast(errorText(e))
    }
  }

  const refresh = (r: Rental, msg: string) => {
    setCur(r)
    setPanel(undefined)
    setText('')
    setMoney('')
    toast(msg)
    load()
  }

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    try {
      await fn()
    } catch (e) {
      toast(errorText(e))
      if (e instanceof ApiError && e.status === 409 && cur) openRental(cur)
    } finally {
      setBusy(false)
    }
  }

  const scanCustomer = async () => {
    const res = await scan.scan()
    if (res) setCode(res.value)
  }

  const rentOut = () =>
    run(async () => {
      if (!copy || !code) return toast(t('请先扫顾客的身份码'))
      const n = Number(days)
      if (!Number.isInteger(n) || n < 1) return toast(t('租期要是正整数天'))
      const r = await rentals.create({ copy_id: copy.id, identity_code: code, days: n, note: note.trim() || null })
      setCode('')
      setNote('')
      setCopy({ ...copy, status: 'RENTED' })
      refresh(r, r.status === 'PENDING' ? t('已登记，押金 {{amount}} 待付', { amount: yuan(r.deposit_fen) }) : t('已租出'))
    })

  const startPanel = async (p: Panel) => {
    if (!cur) return
    setPanel(panel === p ? undefined : p)
    setText('')
    setMoney('')
    setCond('OK')
    setQuote(undefined)
    if (p === 'return') {
      try {
        setQuote(await rentals.quote(cur.id))
      } catch (e) {
        toast(errorText(e))
      }
    }
  }

  const submit = () =>
    run(async () => {
      if (!cur || !panel) return
      const fen = money.trim() ? yuanToFen(money) : 0
      if (fen === null) return toast(t('金额格式不对'))
      if (panel === 'cancel') {
        if (!text.trim()) return toast(t('请填写取消原因'))
        refresh(await rentals.cancel(cur.id, text.trim()), t('已取消'))
      } else if (panel === 'extend') {
        const n = Number(text)
        if (!Number.isInteger(n) || n < 1) return toast(t('从现在起再租几天？'))
        refresh(await rentals.extend(cur.id, n, cur.version), t('已延期'))
      } else if (panel === 'return') {
        if (cond !== 'OK' && !text.trim()) return toast(t('缺件或损坏要写说明'))
        if (!(await confirm(t('归还验收'), t('验收结果：{{result}}，确认归还？', { result: dictLabel('gam.condition', cond) })))) return
        const r = await rentals.giveBack(cur.id, { condition: cond, note: text.trim() || null, damage_fen: fen, version: cur.version })
        refresh(r, r.fee_order_id ? t('已归还，请收取费用') : t('已归还'))
      } else {
        if (!text.trim()) return toast(t('请填写原因'))
        if (!(await confirm(t('登记丢失'), t('押金将被没收，这盒会退役，确认？')))) return
        refresh(await rentals.lost(cur.id, { reason: text.trim(), damage_fen: fen, version: cur.version }), t('已登记丢失'))
      }
    })

  if (!session) return <View className='page muted'>{t('加载中…')}</View>

  const overdue = (r: Rental) => r.status === 'OVERDUE'
  const feeDue = cur?.fee_order_id && cur.fee_status === 'OUTSTANDING'

  return (
    <View className='page s15'>

      {copy && copy.status === 'ON_SHELF' && can('gam.rental') && (
        <View className='card'>
          <View className='card__title'>
            <Text>
              {t('租出 {{title}}（{{code}}）', { title: copy.title_name, code: copy.code })}
            </Text>
          </View>
          {cfg && !cfg.enabled && <Text className='error'>{t('本店已关闭租借（后台 M-06 设置）')}</Text>}
          <View className='row'>
            <Text>{code ? t('已扫顾客身份码') : t('顾客身份码')}</Text>
            <Button size='mini' onClick={scanCustomer}>
              {code ? t('重扫') : t('扫码')}
            </Button>
          </View>
          <View className='row'>
            <Text>{t('租期（天，最多 {{n}}）', { n: cfg?.max_days ?? '—' })}</Text>
            <Input className='field' type='number' value={days} onInput={(e) => setDays(e.detail.value)} />
          </View>
          <Input className='field' placeholder={t('备注（选填，不要写手机号等个人信息）')} maxlength={64} value={note} onInput={(e) => setNote(e.detail.value)} />
          {cfg && (
            <Text className='muted'>
              {t('押金 {{amount}}', { amount: cfg.deposit_fen ? yuan(cfg.deposit_fen) : t('不收') })} ·{' '}
              {t('租金 {{amount}}', { amount: cfg.rent_fen_per_day ? t('{{amount}}/天', { amount: yuan(cfg.rent_fen_per_day) }) : t('免费') })}
              {cfg.overdue_fen_per_day ? ` · ${t('逾期 {{amount}}/天', { amount: yuan(cfg.overdue_fen_per_day) })}` : ''}
            </Text>
          )}
          <Button type='primary' loading={busy || undefined} disabled={busy || !code || undefined} onClick={rentOut}>
            {t('登记租出')}
          </Button>
        </View>
      )}

      {cur && (
        <View className='card'>
          <View className='row'>
            <Text className='list__title'>
              {t('{{title}}（{{n}}）', { title: cur.title_name, n: cur.copy_code })} · {dictLabel('gam.rental_status', cur.status)}
            </Text>
            {overdue(cur) && <Text className='tag tag--danger'>{t('逾期')}</Text>}
          </View>
          <View className='kv'>
            <Text className='kv__k'>{t('顾客')}</Text>
            <Text>
              {cur.user_nickname ?? ''} {cur.user_code ?? ''}
            </Text>
          </View>
          <View className='kv'>
            <Text className='kv__k'>{t('租出 / 到期')}</Text>
            <Text className={overdue(cur) ? 'error' : ''}>
              {fmt(cur.started_at ?? cur.rented_at)} / {fmt(cur.due_at)}
            </Text>
          </View>
          <View className='kv'>
            <Text className='kv__k'>{t('押金')}</Text>
            <Text>
              {cur.deposit_fen ? yuan(cur.deposit_fen) : ''} {depositText(cur)}
            </Text>
          </View>
          {cur.note && <Text className='muted'>{t('备注：{{text}}', { text: cur.note })}</Text>}
          {cur.status === 'RETURNED' && (
            <View>
              <View className='row'>
                <Text>{t('验收')}</Text>
                <Text>
                  {cur.condition ? dictLabel('gam.condition', cur.condition) : ''} {cur.condition_note ?? ''}
                </Text>
              </View>
              <View className='row'>
                <Text>{t('费用（租金 + 逾期 + 赔偿）')}</Text>
                <Text>
                  {yuan(cur.rent_fen)} + {yuan(cur.overdue_fen)} + {yuan(cur.damage_fen)}
                </Text>
              </View>
            </View>
          )}
          {cur.cancel_reason && <Text className='muted'>{t('取消原因：{{text}}', { text: tt(cur.cancel_reason) })}</Text>}

          <View className='row row--end'>
            {cur.status === 'PENDING' && cur.deposit_order_id && (
              <Button size='mini' type='primary' onClick={() => nav.to(`${ROUTES.staff.S07Checkout}?order=${cur.deposit_order_id}`)}>
                {t('收押金')}
              </Button>
            )}
            {feeDue && (
              <Button size='mini' type='primary' onClick={() => nav.to(`${ROUTES.staff.S07Checkout}?order=${cur.fee_order_id}`)}>
                {t('收取费用')}
              </Button>
            )}
            {cur.status === 'PENDING' && (
              <Button size='mini' onClick={() => startPanel('cancel')}>
                {t('取消')}
              </Button>
            )}
            {(cur.status === 'ACTIVE' || cur.status === 'OVERDUE') && (
              <>
                <Button size='mini' type={panel === 'return' ? 'primary' : 'default'} onClick={() => startPanel('return')}>
                  {t('归还验收')}
                </Button>
                <Button size='mini' onClick={() => startPanel('extend')}>
                  {t('延期')}
                </Button>
                {can('gam.catalog.manage') && (
                  <Button size='mini' onClick={() => startPanel('lost')}>
                    {t('登记丢失')}
                  </Button>
                )}
              </>
            )}
          </View>

          {panel === 'return' && (
            <View>
              <Text className='card__title'>{t('配件清单')}</Text>
              {!cur.manifest?.length && <Text className='muted'>{t('这盒还没有录入配件清单')}</Text>}
              {cur.manifest?.map((i, n) => (
                <View key={n} className='row'>
                  <Text>{i.name}</Text>
                  <Text className='muted'>×{i.qty}</Text>
                </View>
              ))}
              <View className='row'>
                {dictOptions<Condition>('gam.condition').map(({ value: c, label }) => (
                  <Button key={c} size='mini' type={cond === c ? 'primary' : 'default'} onClick={() => setCond(c)}>
                    {label}
                  </Button>
                ))}
              </View>
              {quote && (
                <Text className='muted'>
                  {t('租 {{days}}，租金 {{rent}}；逾期 {{overdue}}，逾期费 {{fee}}', { days: t('{{days}} 天', { days: quote.rented_days }), rent: yuan(quote.rent_fen), overdue: t('{{days}} 天', { days: quote.overdue_days }), fee: yuan(quote.overdue_fen) })}
                </Text>
              )}
              <Input className='field' placeholder={cond === 'OK' ? t('说明（选填）') : t('缺了什么 / 哪里损坏（必填）')} maxlength={200} value={text} onInput={(e) => setText(e.detail.value)} />
              <Input className='field' type='digit' placeholder={t('损坏赔偿（元，选填）')} value={money} onInput={(e) => setMoney(e.detail.value)} />
              <Text className='muted'>{t('押金原路全额退回；有费用时生成待付订单，顾客当场付或之后补缴。')}</Text>
            </View>
          )}
          {panel === 'extend' && <Input className='field' type='number' placeholder={t('从现在起再租几天')} value={text} onInput={(e) => setText(e.detail.value)} />}
          {panel === 'cancel' && <Input className='field' placeholder={t('取消原因（必填）')} maxlength={200} value={text} onInput={(e) => setText(e.detail.value)} />}
          {panel === 'lost' && (
            <View>
              <Input className='field' placeholder={t('原因（必填）')} maxlength={200} value={text} onInput={(e) => setText(e.detail.value)} />
              <Input className='field' type='digit' placeholder={t('丢失赔偿（元，选填）')} value={money} onInput={(e) => setMoney(e.detail.value)} />
            </View>
          )}
          {panel && (
            <Button size='mini' type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
              {t('确认')}
            </Button>
          )}
        </View>
      )}

      {/* 定稿 S-15：页头右侧「扫码租出」（扫盒子码到库存详情再租出） */}
      <Text className='nav-aside nav-aside--btn' onClick={() => scanAndOpen(true)}>
        {t('扫码租出')}
      </Text>
      <View className='seg seg--dark'>
        <Text className={`seg__item ${view === 'open' ? 'seg__item--active' : ''}`} onClick={() => setView('open')}>
          {t('未结束')}{view === 'open' && list?.length ? ` ${list.length}` : ''}
        </Text>
        <Text className={`seg__item ${view === 'recent' ? 'seg__item--active' : ''}`} onClick={() => setView('recent')}>
          {t('最近归还')}
        </Text>
      </View>
      {list?.length === 0 && (
        <View className='card muted'>{view === 'open' ? t('没有未结束的租借') : t('最近 30 天没有结束的租借')}</View>
      )}
      {list?.map((r) => (
        <View key={r.id} className='card s15-card'>
          <View className='s15-card__head' onClick={() => openRental(r)}>
            <Text className='cover'>{r.title_name.slice(0, 1)}</Text>
            <View className='list__main'>
              <Text className='list__title'>
                {r.title_name} <Text className='s15__code'>{r.copy_code.split('-').pop()}</Text>
              </Text>
              <Text className='muted'>
                {r.user_nickname ? `${r.user_nickname.slice(0, 1)}*` : (r.user_code ?? '')} ·{' '}
                {isOpen(r) ? t('到期 {{time}}', { time: r.due_at ? fmt(r.due_at) : '—' }) : fmt(r.status_at)}
              </Text>
            </View>
            <Text className={overdue(r) ? 'tag tag--danger' : dictTag('gam.rental_status', r.status)}>
              {overdue(r) && r.status !== 'OVERDUE' ? t('逾期') : dictLabel('gam.rental_status', r.status)}
            </Text>
          </View>
          <View className='s15-card__foot'>
            <Text className='muted'>{r.deposit_fen ? t('押金{{status}}', { status: depositText(r) }) : depositText(r)}{isOpen(r) ? ` · ${t('租金按天由系统计算')}` : ''}</Text>
            {r.status === 'PENDING' && (
              <View className='row s15-card__ops'>
                <Text className='btn btn--ghost btn--small' onClick={() => openRental(r, 'cancel')}>
                  {t('取消')}
                </Text>
                {r.deposit_order_id && (
                  <Text className='btn btn--primary btn--small' onClick={() => nav.to(`${ROUTES.staff.S07Checkout}?order=${r.deposit_order_id}`)}>
                    {t('收押金')}
                  </Text>
                )}
              </View>
            )}
            {(r.status === 'ACTIVE' || r.status === 'OVERDUE') && (
              <View className='row s15-card__ops'>
                <Text className='btn btn--ghost btn--small' onClick={() => openRental(r, 'extend')}>
                  {t('延期')}
                </Text>
                <Text className={`btn btn--small ${overdue(r) ? 'btn--primary' : 'btn--ghost'}`} onClick={() => openRental(r, 'return')}>
                  {t('归还验收')}
                </Text>
              </View>
            )}
          </View>
        </View>
      ))}
      <View className='note'>{t('归还验收按配件清单清点；缺件或损坏要写说明，可填赔偿。押金原路全额退回，有费用时生成待付订单。丢失：押金没收，这盒退役。')}</View>
    </View>
  )
}
