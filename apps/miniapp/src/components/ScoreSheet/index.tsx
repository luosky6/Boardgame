import { Image, Input, ScrollView, Text, View } from '@tarojs/components'
import { useEffect, useRef, useState } from 'react'
import { confirm, layout, nav, photo as camera, toast } from '@/adapters'
import Icon from '@/components/Icon'
import Sheet from '@/components/Sheet'
import { usePageView } from '@/hooks/usePageView'
import { tt, useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { ApiError, errorText, newIdempotencyKey } from '@/services/api'
import { matches, type MatchOptions } from '@/services/matches'
import { lessonKey, rules } from '@/services/rules'
import { keptScore, score } from '@/services/score'
import {
  addRound, COLORS, dropRound, fillZero, filled, firstGap, itemDone, lead, loses, MAX_ROUNDS, newDraft, onceFor, paint, parts, press, put, read, resize, roundDone, taken, toInput, toMatch, touched, typed,
  type Cell, type Draft, type Item, type ScoreResult
} from '@/services/scoreSheet'
import './index.scss'

interface Props {
  editionId: string
  /** 店员速算：第一列叫"玩家 1"，不能保存 */
  staff?: boolean
  tableId?: string
  /** 给哪次到店登分；不给就是现在这次 */
  visit?: string
}

type Over = 'setup' | 'resume' | 'ask' | 'save' | 'rule'
type Pos = { player: number; part: number; fresh: boolean }
/** 中文说明排在英文原文前面 */
const CJK = /[\u4e00-\u9fff]/
const TOP: Pos = { player: 0, part: 0, fresh: true }

const DOTS: Record<string, string> = { 红: 'red', 蓝: 'blue', 绿: 'green', 黄: 'yellow', 黑: 'black', 白: 'white', 紫: 'purple', 橙: 'orange', 灰: 'gray', 棕: 'brown', 粉: 'pink' } // i18n-exempt 接口规定的颜色取值
export const PlayerDot = ({ color, big = false }: { color?: string | null; big?: boolean }) => <View className={`score__dot ${big ? 'score__dot--big' : ''} ${color ? `score__dot--${DOTS[color]}` : ''}`} />

/**
 * 结算分数（S35）：C-24 顾客端和 S-19 店员端共用。
 * 一次填一项，数字键盘固定在底部；得分、名次、平局都由后端算，页面只显示。
 */
export default function ScoreSheet({ editionId, staff = false, tableId, visit }: Props) {
  const { t } = useT()
  const [d, setD] = useState<Draft>()
  const [art, setArt] = useState<Record<string, string>>({})
  const [failed, setFailed] = useState('')
  const [over, setOver] = useState<Over>()
  const [summary, setSummary] = useState(false)
  const [at, setAt] = useState<Pos>(TOP)
  /** 从总分点进来改一格：改完直接回到总分 */
  const [fixing, setFixing] = useState(false)
  const [got, setGot] = useState<{ key: string; r: ScoreResult }>()
  const [offline, setOffline] = useState('')
  /** 填到一半计分表停用了：不等填完就告诉玩家 */
  const [stopped, setStopped] = useState(false)
  const [asking, setAsking] = useState<ScoreResult['ask']>(null)
  const [opts, setOpts] = useState<MatchOptions>()
  const [saved, setSaved] = useState(false)
  /** 结算照片只在这次打开时留着，不存在手机里 */
  const [photo, setPhoto] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [lesson, setLesson] = useState(false)
  const once = useRef({ body: '', key: '' })
  // 店员没选桌时另存一份，不和自己当顾客玩时填的混在一起
  const keep = lessonKey(editionId, staff ? (tableId ?? 'staff') : undefined)
  usePageView(staff ? 'S-19' : 'C-24', undefined, undefined, d ? t('{{name}} · 结算分数', { name: d.sheet.name }) : undefined)

  const fetchSheet = () => score.sheet(editionId, staff ? tableId : undefined, visit)
  const load = async () => {
    let old: Draft | undefined
    setFailed('')
    try {
      const sheet = await fetchSheet()
      setArt(Object.fromEntries(sheet.art.map((x) => [x.name, x.src])))
      old = keptScore.get(keep, sheet.seat_id)
      if (!old || !touched(old)) {
        setD(newDraft(sheet))
        return setOver('setup')
      }
    } catch (e) {
      old = keptScore.latest(keep, visit)
      if (!old || !touched(old)) return setFailed(errorText(e))
    }
    if (old) {
      once.current = old.once ?? once.current
      setD(old)
      setOver('resume')
    }
  }
  useEffect(() => {
    void load()
    rules
      .games(staff ? tableId : undefined)
      .then((r) => setLesson(r.games.some((g) => g.edition_id === editionId && g.has_lesson)))
      .catch(() => undefined)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editionId, visit])

  // 填的内容一变就记在本机
  useEffect(() => {
    if (d && touched(d) && !saved) keptScore.set(keep, { ...d, once: once.current })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [d, saved])
  // 停一下再请后端算
  const input = d && toInput(d)
  const key = JSON.stringify(input)
  const [tries, setTries] = useState(0)
  useEffect(() => {
    if (!d || !input || !touched(d)) return
    let live = true
    const timer = setTimeout(() => {
      score
        .calculate(d.sheet.id, input, d.sheet.seat_id)
        .then((r) => {
          if (!live) return
          setGot({ key, r })
          setOffline('')
          setStopped(false)
        })
        .catch((e) => live && (setOffline(errorText(e)), setStopped(e instanceof ApiError && e.code === 'RUL_SHEET_OFF')))
    }, 200)
    return () => {
      live = false
      clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, d?.sheet.id, tries])

  const step = d ? `${d.round}-${d.item}` : ''
  useEffect(() => {
    // 人多时正在填的一行可能在键盘后面
    if (!summary && d && d.colors.length > 4) layout.scrollTo(at.player > 2 ? `#score-p${at.player - 2}` : undefined)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [at.player, step, summary])

  if (!d)
    return (
      <View className='page score score--none' onClick={() => failed && void load()}>
        <Text className='muted'>{failed ? t('{{error}}，点这里重试', { error: failed }) : t('加载中…')}</Text>
      </View>
    )

  const sheet = d.sheet
  const mates = d.mates ?? {}
  const setMates = (m: Record<number, string>) => setD({ ...d, mates: m })
  const x: Item = sheet.items[d.item]
  const n = d.colors.length
  const who = Array.from({ length: n }, (_, i) => i)
  const byRound = sheet.mode === 'ROUNDS'
  const rows = d.rounds[d.round]
  const r = got?.key === key ? got.r : undefined
  const end = d.end ?? sheet.end
  const nameOf = (i: number) => (i || staff ? t('玩家 {{n}}', { n: i + 1 }) : t('我'))
  /** 以数字结尾的名字后面空一格："玩家 2 获胜" */
  const names = (list: number[]) => list.map(nameOf).join(t('、')) + (list[list.length - 1] || staff ? ' ' : '')
  const pic = (name?: string | null, cls = '') => (name && art[name] ? <Image className={`score__art ${cls}`} src={art[name]} mode='aspectFit' /> : null)

  const goItem = (item: number, round = d.round) => {
    setFixing(false)
    setAt(TOP)
    if (item >= sheet.items.length) return setSummary(true)
    setSummary(false)
    setD({ ...d, item, round })
  }
  const toSummary = () => {
    setFixing(false)
    setSummary(true)
  }
  const edit = (round: number, item: number, player: number, part = 0, fix = true) => {
    if (saved) return toast(t('这一局已经保存，要重新算请点“再算一局”'))
    setD({ ...d, round, item })
    setAt({ player, part, fresh: true })
    setFixing(fix)
    setSummary(false)
  }
  const set = (player: number, v: Cell, part = 0) => setD(put(d, player, x, v, part))
  const tap = (k: string) => {
    set(at.player, press(x, read(x, rows[at.player][x.key], at.part), k, at.fresh), at.part)
    setAt({ ...at, fresh: false })
  }
  const lastPart = at.part >= parts(x) - 1
  const forward = () => {
    if (!lastPart) return setAt({ ...at, part: at.part + 1, fresh: true })
    if (fixing) return toSummary()
    if (at.player < n - 1) return setAt({ player: at.player + 1, part: 0, fresh: true })
    goItem(d.item + 1)
  }
  const afterItem = fixing
    ? t('改好了，回到总分')
    : d.item < sheet.items.length - 1
      ? t('下一项：{{name}}', { name: sheet.items[d.item + 1].name })
      : byRound
        ? t('这一轮填完了')
        : t('查看总分')
  const goText = !lastPart && x.kind === 'SET' ? t('下一项：{{name}}', { name: x.symbols[at.part + 1] }) : fixing || at.player === n - 1 ? afterItem : t('下一位：{{name}}', { name: nameOf(at.player + 1) })

  const setPlayers = async (count: number) => {
    if (count < n && loses(d, count) && !(await confirm(t('减少人数'), t('去掉的玩家填过的数字会清掉。')))) return
    setD(resize(d, count))
    setAt(TOP)
  }
  /** 再算一局：沿用人数、颜色和结束条件。先取到计分表再清掉这一局，取不到就留在原处 */
  const restart = async () => {
    if (busy) return
    setBusy(true)
    try {
      const got2 = await fetchSheet()
      const fresh = newDraft(got2, got2.counts.includes(n) ? n : undefined)
      keptScore.clear(keep, sheet.seat_id)
      setPhoto(undefined)
      once.current = { body: '', key: '' }
      setArt(Object.fromEntries(got2.art.map((y) => [y.name, y.src])))
      setD(got2.counts.includes(n) ? { ...fresh, colors: d.colors, end: d.end } : fresh)
      setSaved(false)
      setSummary(false)
      setAt(TOP)
      setFixing(false)
      setGot(undefined)
      setOffline('')
      setStopped(false)
      setOver('setup')
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  /** 没保存就再算一局，填的内容找不回来，先问一声 */
  const askRestart = async () => {
    if (!saved && !(await confirm(t('这一局还没有保存'), t('再算一局会清掉现在填写的分数。')))) return
    await restart()
  }
  const loadMates = () =>
    matches
      .options()
      .then(setOpts)
      .catch(() => undefined) // 取不到同桌的人时仍可以只保存自己的
  const openSave = () => {
    setOver('save')
    void loadMates()
  }
  const save = async () => {
    if (!r || busy) return
    const body = toMatch(d, !r.ended)
    once.current = onceFor(body, once.current, newIdempotencyKey)
    keptScore.set(keep, { ...d, once: once.current })
    setBusy(true)
    try {
      const m = await score.save(sheet.id, body, once.current.key)
      const lost = photo ? await matches.putPhoto(m.id, photo).then(() => false, () => true) : false
      keptScore.clear(keep, sheet.seat_id)
      setSaved(true)
      setOver(undefined)
      toast(lost ? t('对局已保存，照片没有传上去，可以在“我的对局”里补上') : t('已保存到我的对局'))
    } catch (e) {
      if (e instanceof ApiError && e.code === 'GAM_MATCH_PLAYERS') {
        setMates({})
        void loadMates()
      }
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const takePhoto = () =>
    camera
      .pick()
      .then((x2) => x2 && setPhoto(x2))
      .catch((e) => toast(errorText(e)))
  /** 只有现在这次到店能选同桌的人 */
  const seated = opts?.at_table && opts.seat_id === sheet.seat_id ? opts.mates : []
  const openLesson = () =>
    nav.to(
      staff
        ? `${ROUTES.staff.S18Rules}?edition_id=${editionId}&part=END&players=${n}${tableId ? `&table_id=${tableId}` : ''}`
        : `${ROUTES.customer.C23Rules}?edition_id=${editionId}&part=END&players=${n}`
    )

  // —— 填写 ——
  const cellBox = (i: number, k: number) => {
    const v = read(x, rows[i][x.key], k)
    const on = at.player === i && at.part === k
    return (
      <View key={k} className={`score__cell ${on ? 'score__cell--on' : v == null ? 'score__cell--empty' : ''} ${x.kind === 'SET' ? 'score__cell--part' : ''}`} onClick={() => setAt({ player: i, part: k, fresh: true })}>
        <Text>{v ?? (on || x.kind === 'SET' ? '' : t('未填'))}</Text>
      </View>
    )
  }
  const pick = (i: number, v: boolean | string, label: string) => {
    const off = typeof v === 'string' && taken(rows, x, v, i)
    const o = x.kind === 'CHOICE' ? x.options.find((y) => y.key === v) : undefined
    return (
      <View
        key={String(v)}
        className={`seg__item ${rows[i][x.key] === v ? 'seg__item--active' : ''} ${off ? 'score__off' : ''}`}
        onClick={() => (off ? toast(t('“{{name}}”最多选 {{n}} 位', { name: label, n: o?.max_players })) : set(i, v))}
      >
        {label}
      </View>
    )
  }
  const line = (i: number) => {
    const gain = r && x.kind !== 'POINTS' && x.kind !== 'CHECK' && x.kind !== 'CHOICE' && !byRound ? r.players[i]?.parts[d.item] : undefined
    return (
      <View key={i} id={`score-p${i}`} className={`score__row ${x.kind === 'CHOICE' ? 'score__row--wrap' : ''}`}>
        <View className='score__name'>
          <PlayerDot color={d.colors[i]} />
          <Text>{nameOf(i)}</Text>
        </View>
        {gain != null && <Text className='score__gain'>{t('得 {{n}} 分', { n: gain })}</Text>}
        {x.kind === 'CHECK' && <View className='seg seg--light score__seg score__seg--two'>{[pick(i, true, t('达成')), pick(i, false, t('没有'))]}</View>}
        {x.kind === 'CHOICE' && <View className='seg seg--light score__seg'>{x.options.map((o) => pick(i, o.key, o.label))}</View>}
        {typed(x) && <View className='score__cells'>{Array.from({ length: parts(x) }, (_, k) => cellBox(i, k))}</View>}
      </View>
    )
  }
  const digit = (k: string, cls = '') => (
    <View key={k} className={`score__key ${cls}`} onClick={() => tap(k)}>
      <Text>{k}</Text>
    </View>
  )
  const fn = (k: string, label: string, body = <Text>{label}</Text>) => (
    <View className='score__key score__key--fn' aria-label={label} onClick={() => tap(k)}>
      {body}
    </View>
  )
  const negative = 'min' in x && x.min < 0
  const fill = (
    <>
      <View className='score__head'>
        {pic(x.art, 'score__art--big')}
        <View className='score__title'>
          <Text className='score__item'>{byRound ? t('第 {{n}} 轮 · {{name}}', { n: d.round + 1, name: x.name }) : x.name}</Text>
          <Text className='score__how'>{x.how}</Text>
        </View>
        <Text className='score__link' onClick={() => setOver('rule')}>
          {t('查看规则')}
        </Text>
      </View>
      {x.kind === 'SET' && (
        <View className='score__symbols'>
          {x.symbols.map((s, k) => (
            <View key={s} className='score__symbol'>
              {pic(x.symbol_art?.[k])}
              <Text>{s}</Text>
            </View>
          ))}
        </View>
      )}
      {stopped && <Text className='note note--warn'>{offline}</Text>}
      {who.map(line)}
      {byRound && d.round > 0 && d.round === d.rounds.length - 1 && !touched({ ...d, rounds: [rows] }) && (
        <View
          className='score__zero'
          onClick={() => {
            setD(dropRound(d))
            setAt(TOP)
            toSummary()
          }}
        >
          <Text>{t('不记这一轮了')}</Text>
        </View>
      )}
      {typed(x) && !itemDone(d, x) && (
        <View
          className='score__zero'
          onClick={() => {
            const next = fillZero(d, x)
            setD(fixing || d.item === sheet.items.length - 1 ? next : { ...next, item: d.item + 1 })
            setAt(TOP)
            if (fixing || d.item === sheet.items.length - 1) toSummary()
          }}
        >
          <Text>{t('其余的都是 0')}</Text>
        </View>
      )}
      {typed(x) ? (
        <View className='bottom-bar score__pad'>
          {['1', '2', '3'].map((k) => digit(k))}
          {fn('del', t('删除'), <Icon name='backspace' size={44} />)}
          {['4', '5', '6'].map((k) => digit(k))}
          {fn('dec', '－1')}
          {['7', '8', '9'].map((k) => digit(k))}
          {fn('inc', '＋1')}
          {negative && fn('neg', t('正负'))}
          {digit('0', negative ? '' : 'score__key--wide')}
          <View className='score__key score__key--go' onClick={forward}>
            <Text>{goText}</Text>
          </View>
        </View>
      ) : (
        <View className='bottom-bar score__bar'>
          {!fixing && d.item > 0 && (
            <View className='btn btn--ghost' onClick={() => goItem(d.item - 1)}>
              {t('上一项')}
            </View>
          )}
          <View className='btn btn--primary' onClick={() => (fixing ? toSummary() : goItem(d.item + 1))}>
            {afterItem}
          </View>
        </View>
      )}
    </>
  )

  // —— 总分 ——
  const total = (i: number) => r?.players[i]?.total
  const done = !!r && !r.missing && !r.ask && r.ended
  const gap = firstGap(d)
  const banner = (): { title: string; text: string; tone?: 'warn' | 'win' } => {
    if (gap) return { tone: 'warn', title: t('还有内容没有填'), text: t('点表格里的“未填”可以直接去补，填完才有名次') }
    if (!r) return offline ? { tone: 'warn', title: t('暂时算不出总分'), text: t('{{error}}，点这里重试', { error: offline }) } : { title: t('正在计算…'), text: t('马上就好') }
    if (r.ask) return { tone: 'warn', title: t('{{names}}同分', { names: names(r.ask.players) }), text: t('还要比较{{name}}才能分出胜负', { name: r.ask.name }) }
    if (!r.ended)
      return {
        title: end?.points ? t('还没有人达到 {{n}} 分', { n: end.points }) : t('还没有打完 {{n}} 轮', { n: end?.rounds }),
        text: sheet.win === 'LOW' ? t('目前{{names}}的分数最少，可以继续记下一轮', { names: names(r.winners) }) : t('目前{{names}}的分数最高，可以继续记下一轮', { names: names(r.winners) })
      }
    if (n === 1) return { title: t('一共 {{n}} 分', { n: total(0) }), text: sheet.scope }
    const by = lead(r)
    const top = total(r.winners[0])
    const level = who.filter((i) => total(i) === top).length > 1
    return {
      tone: 'win',
      title: r.winners.length > 1 ? t('{{names}}共同获胜', { names: names(r.winners) }) : r.winners[0] === 0 && !staff ? t('你赢了') : t('{{names}}获胜', { names: names(r.winners) }),
      text: level || !by ? sheet.tie_note : sheet.win === 'LOW' ? t('{{n}} 分，比第二名少 {{by}} 分', { n: top, by }) : t('{{n}} 分，比第二名多 {{by}} 分', { n: top, by })
    }
  }
  const lines = byRound
    ? d.rounds.map((_, k) => ({ key: `r${k}`, name: t('第 {{n}} 轮', { n: k + 1 }), art: sheet.items[0].art, of: (i: number) => (r ? r.players[i].rounds[k] : undefined), ok: (i: number) => sheet.items.every((y) => filled(y, d.rounds[k][i][y.key])), go: (i: number) => edit(k, Math.max(0, sheet.items.findIndex((y) => !filled(y, d.rounds[k][i][y.key]))), i) }))
    : sheet.items.map((y, k) => ({ key: y.key, name: y.name, art: y.art, of: (i: number) => (r ? r.players[i].parts[k] : undefined), ok: (i: number) => filled(y, d.rounds[0][i][y.key]), go: (i: number) => edit(0, k, i) }))
  const winner = (i: number) => (done && n > 1 && r.winners.includes(i) ? 'score__td--win' : '')
  const total_ = () => {
    const b = banner()
    return (
      <>
        <View className={`score__banner ${b.tone === 'warn' ? 'score__banner--warn' : ''}`} onClick={() => !gap && !r && offline && setTries((k) => k + 1)}>
          {b.tone === 'win' && <Icon name='star' size={56} />}
          <View className='score__title'>
            <Text className='score__result'>{b.title}</Text>
            <Text className='score__how'>{b.text}</Text>
          </View>
        </View>
        <ScrollView scrollX className='score__scroll'>
          <View className='score__table'>
            <View className='score__tr score__tr--head'>
              <View className='score__th' />
              {who.map((i) => (
                <View key={i} className={`score__td ${winner(i)}`}>
                  <PlayerDot color={d.colors[i]} />
                  <Text>{nameOf(i)}</Text>
                </View>
              ))}
            </View>
            {lines.map((l) => (
              <View key={l.key} className='score__tr'>
                <View className='score__th'>
                  {pic(l.art, 'score__art--small')}
                  <Text>{l.name}</Text>
                </View>
                {who.map((i) => (
                  <View key={i} className={`score__td ${winner(i)}`} onClick={() => l.go(i)}>
                    {l.ok(i) ? <Text>{l.of(i) ?? '…'}</Text> : <Text className='score__miss'>{t('未填')}</Text>}
                  </View>
                ))}
              </View>
            ))}
            <View className='score__tr score__tr--sum'>
              <View className='score__th'>
                <Text>{t('总分')}</Text>
              </View>
              {who.map((i) => (
                <View key={i} className={`score__td ${winner(i)}`}>
                  <Text className='score__total'>{total(i) ?? '—'}</Text>
                  {done && n > 1 && <Text className='score__rank'>{t('第 {{n}} 名', { n: r.players[i].rank })}</Text>}
                </View>
              ))}
            </View>
          </View>
        </ScrollView>
        <View className='note score__note'>
          {!saved && <Text>{t('点任意一格都可以回去修改。')}</Text>}
          <Text>{sheet.scope}</Text>
          {again && !r?.ask && (
            <Text
              className='score__link'
              onClick={() => {
                setAsking(again)
                setOver('ask')
              }}
            >
              {t('修改{{name}}', { name: again.name })}
            </Text>
          )}
          {sheet.expansions.length > 0 && <Text>{t('桌上还有{{names}}，扩展的分数请自己加。', { names: sheet.expansions.map((e) => t('《{{name}}》', { name: e })).join(t('、')) })}</Text>}
        </View>
        <View className='bottom-bar score__bar'>{foot()}</View>
      </>
    )
  }
  const button = (text: string, go: () => void, main = false, off = false) => (
    <View className={`btn ${main ? 'btn--primary' : 'btn--ghost'} ${off ? 'btn--disabled' : ''}`} onClick={() => !off && go()}>
      {text}
    </View>
  )
  const foot = () => {
    if (gap) return button(t('去填没有填的'), () => edit(gap.round, gap.item, gap.player, gap.part, false), true)
    if (r?.ask)
      return button(t('填写{{name}}', { name: r.ask.name }), () => {
        setAsking(r.ask)
        setOver('ask')
      }, true)
    if (byRound && r && !r.ended)
      return (
        <>
          {!staff && button(t('提前结束并保存'), openSave)}
          {d.rounds.length < MAX_ROUNDS && button(t('记下一轮'), () => {
            setD(addRound(d))
            setAt(TOP)
            setFixing(false)
            setSummary(false)
          }, true)}
        </>
      )
    if (staff) return button(t('再算一局'), () => void restart(), true)
    return (
      <>
        {button(t('再算一局'), () => void askRestart())}
        {saved ? button(t('查看我的对局'), () => nav.to(ROUTES.customer.C18Matches), true) : button(t('保存到我的对局'), openSave, true, !done)}
      </>
    )
  }

  const chips = byRound ? d.rounds.map((_, k) => ({ name: t('第 {{n}} 轮', { n: k + 1 }), ok: roundDone(d, k), on: !summary && d.round === k, go: () => goItem(0, k) })) : sheet.items.map((y, k) => ({ name: y.name, ok: itemDone(d, y), on: !summary && d.item === k, go: () => goItem(k) }))
  const onAt = summary ? chips.length : byRound ? d.round : d.item
  const head = (title: string) => (
    <View className='row'>
      <Text className='card__title'>{title}</Text>
      <View className='score__close' aria-label={t('关闭')} onClick={() => !busy && setOver(undefined)}>
        <Icon name='close' size={40} />
      </View>
    </View>
  )
  /** 填过的同分数字可以再改 */
  const tie = sheet.ties.find((y) => y.ask && d.ties[y.ask])
  const again = !saved && tie?.ask ? { key: tie.ask, name: tie.name, how: tie.how ?? '', min: tie.min, max: tie.max, players: who.filter((i) => d.ties[tie.ask!][i] != null) } : undefined
  const asked = asking ?? undefined // 弹层收起的动画里内容还在
  const tieOf = (i: number) => (asked && d.ties[asked.key]?.[i]) ?? null
  const tieSet = (i: number, by: number) =>
    asked && setD({ ...d, ties: { ...d.ties, [asked.key]: who.map((k) => (k === i ? Math.max(asked.min, Math.min(asked.max, (tieOf(k) ?? 0) + by)) : tieOf(k))) } })

  return (
    <View className={`page score ${summary || !typed(x) ? '' : 'score--pad'}`}>
      <View className='nav-aside nav-aside--tag score__count' onClick={() => !saved && setOver('setup')}>
        {t('{{n}} 人', { n })}
      </View>
      <ScrollView scrollX className='score__steps' scrollIntoView={onAt > 1 ? `score-s${onAt - 1}` : 'score-s0'} scrollWithAnimation>
        <View className='score__steps-row'>
          {[...chips, { name: t('总分'), ok: false, on: summary, go: toSummary }].map((c, k) => (
            <View key={k} id={`score-s${k}`} className={`score__step ${c.on ? 'score__step--on' : c.ok ? 'score__step--ok' : ''}`} onClick={() => (saved && k < chips.length ? undefined : c.go())}>
              {c.ok && !c.on && <Icon name='check' size={26} />}
              <Text>{c.name}</Text>
            </View>
          ))}
        </View>
      </ScrollView>
      {summary ? total_() : fill}

      <Sheet open={over === 'setup'} onClose={() => setOver(undefined)} dim>
        {head(t('这一局有几个人'))}
        <View className='chips score__counts'>
          {sheet.counts.map((c) => (
            <Text key={c} className={`chip ${c === n ? 'chip--on' : ''}`} onClick={() => void setPlayers(c)}>
              {t('{{n}} 人', { n: c })}
            </Text>
          ))}
        </View>
        <Text className='muted'>{t('每个人用的颜色（可以不选，方便对照桌面）')}</Text>
        <View className='score__colors'>
          {who.map((i) => (
            <View key={i} className='score__color'>
              <Text className='score__color-name'>{nameOf(i)}</Text>
              {COLORS.map((c) => (
                <View key={c} className={`score__swatch ${d.colors[i] === c ? 'score__swatch--on' : ''}`} onClick={() => setD(paint(d, i, c))}>
                  <PlayerDot color={c} big />
                </View>
              ))}
            </View>
          ))}
        </View>
        {byRound && sheet.end && end && (
          <View className='score__end'>
            <Text className='muted'>{t('什么时候结束')}</Text>
            <View className='seg seg--light score__seg'>
              <View className={`seg__item ${end.points ? 'seg__item--active' : ''}`} onClick={() => setD({ ...d, end: { points: sheet.end?.points ?? 50, rounds: null } })}>
                {t('达到分数')}
              </View>
              <View className={`seg__item ${end.rounds ? 'seg__item--active' : ''}`} onClick={() => setD({ ...d, end: { points: null, rounds: sheet.end?.rounds ?? 3 } })}>
                {t('玩满几轮')}
              </View>
            </View>
            <View className='row'>
              <Text>{end.points ? t('有人达到多少分结束') : t('一共玩几轮')}</Text>
              <Input
                className='field score__target'
                type='number'
                maxlength={3}
                value={String(end.points ?? end.rounds ?? '')}
                onInput={(e) => {
                  const v = Number.parseInt(e.detail.value, 10)
                  if (v > 0) setD({ ...d, end: end.points ? { points: v, rounds: null } : { points: null, rounds: Math.min(v, 30) } })
                }}
              />
            </View>
          </View>
        )}
        {sheet.expansions.length > 0 && (
          <Text className='note note--warn'>{t('这里只算基础版。桌上还有{{names}}，扩展的分数请自己加。', { names: sheet.expansions.map((e) => t('《{{name}}》', { name: e })).join(t('、')) })}</Text>
        )}
        <View className='btn btn--primary' onClick={() => setOver(undefined)}>
          {touched(d) ? t('接着填写') : t('开始填写')}
        </View>
      </Sheet>

      <Sheet open={over === 'resume'} onClose={() => setOver(undefined)} dim>
        {head(gap ? t('上次没有填完') : t('上次的得分还在'))}
        <Text className='muted'>
          {!gap
            ? t('《{{name}}》，{{n}} 人，已经填完。填写的内容会在这部手机上保留 7 天。', { name: sheet.name, n })
            : t('《{{name}}》，{{n}} 人，填到“{{item}}”。填写的内容会在这部手机上保留 7 天。', { name: sheet.name, n, item: byRound ? t('第 {{n}} 轮', { n: d.round + 1 }) : x.name })}
        </Text>
        <View className='score__ops'>
          {button(t('重新开始'), () => void restart())}
          {button(gap ? t('接着填写') : t('查看总分'), () => {
            setOver(undefined)
            if (!gap) toSummary()
          }, true)}
        </View>
      </Sheet>

      <Sheet open={over === 'ask'} onClose={() => setOver(undefined)} dim>
        {asked && (
          <>
            {head(t('填写{{name}}', { name: asked.name }))}
            <View className='score__asked'>
              {pic(sheet.ties.find((y) => y.ask === asked.key)?.art, 'score__art--big')}
              <Text className='muted'>{t('{{names}}同分。{{how}}。', { names: names(asked.players), how: asked.how })}</Text>
            </View>
            {asked.players.map((i) => (
              <View key={i} className='score__row'>
                <View className='score__name'>
                  <PlayerDot color={d.colors[i]} />
                  <Text>{nameOf(i)}</Text>
                </View>
                <View className='score__stepper' onClick={() => tieSet(i, -1)}>
                  －1
                </View>
                <View className='score__cell'>
                  <Text>{tieOf(i) ?? ''}</Text>
                </View>
                <View className='score__stepper' onClick={() => tieSet(i, 1)}>
                  ＋1
                </View>
              </View>
            ))}
            {button(t('比较结果'), () => setOver(undefined), true, asked.players.some((i) => tieOf(i) == null))}
          </>
        )}
      </Sheet>

      <Sheet open={over === 'save'} onClose={() => !busy && setOver(undefined)} dim>
        {head(t('保存到我的对局'))}
        {r && !r.ended && <Text className='note note--warn'>{t('这一局还没有达到结束条件，会按现在的分数提前结束。')}</Text>}
        {seated.length > 0 && <Text className='muted'>{t('可以选择同桌的人是哪一位玩家。选中后，得分和胜负也会写进对方的对局，对方可以修改，也可以把自己移出。')}</Text>}
        <View className='score__colors'>
          {who.map((i) => (
            <View key={i} className='score__mate'>
              <View className='row'>
                <View className='score__name'>
                  <PlayerDot color={d.colors[i]} />
                  <Text>{nameOf(i)}</Text>
                </View>
                <Text className='score__gain'>{t('{{n}} 分', { n: total(i) ?? '—' })}</Text>
              </View>
              {i > 0 && seated.length > 0 && (
                <View className='chips'>
                  <Text className={`chip ${mates[i] ? '' : 'chip--on'}`} onClick={() => setMates(Object.fromEntries(Object.entries(mates).filter(([k]) => Number(k) !== i)))}>
                    {t('不选择')}
                  </Text>
                  {seated.map((m) => (
                    <Text
                      key={m.user_id}
                      className={`chip ${mates[i] === m.user_id ? 'chip--on' : ''}`}
                      onClick={() => setMates({ ...Object.fromEntries(Object.entries(mates).filter(([, id]) => id !== m.user_id)), [i]: m.user_id })}
                    >
                      {tt(m.display)}
                    </Text>
                  ))}
                </View>
              )}
            </View>
          ))}
        </View>
        <View className='score__photo' onClick={() => !busy && void takePhoto()}>
          {photo ? <Image className='score__photo-img' src={photo} mode='aspectFill' /> : <View className='score__photo-img score__photo-img--none'><Icon name='plus' size={44} /></View>}
          <View className='score__title'>
            <Text>{photo ? t('重新选择结算照片') : t('添加结算照片')}</Text>
            <Text className='score__how'>{t('拍下结算时的桌面。没有照片也能保存，但不计入胜率和以后的排行。')}</Text>
          </View>
        </View>
        {button(t('保存'), () => void save(), true, busy || !r)}
        <Text className='muted center'>{t('对局只供自己查看，不影响任何费用')}</Text>
      </Sheet>

      <Sheet open={over === 'rule'} onClose={() => setOver(undefined)} dim>
        {head(x.name)}
        <ScrollView scrollY className='score__rules'>
          {sheet.cites
            .filter((c) => x.refs.includes(c.code))
            .sort((a, b) => Number(CJK.test(b.text)) - Number(CJK.test(a.text)))
            .map((c) => (
              <View key={c.code} className='score__cite'>
                <Text className='muted'>{[c.label, c.title].filter(Boolean).join(' · ')}</Text>
                <Text userSelect>{c.text}</Text>
              </View>
            ))}
        </ScrollView>
        {lesson && (
          <View className='btn btn--soft' onClick={openLesson}>
            <Icon name='book' size={36} />
            {t('在初次教学里查看怎么算分')}
          </View>
        )}
      </Sheet>
    </View>
  )
}
