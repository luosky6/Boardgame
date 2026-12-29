import { Image, ScrollView, Text, Textarea, View } from '@tarojs/components'
import { dictLabel } from '@boardgame/labels'
import { useDidShow } from '@tarojs/taro'
import { Fragment, useEffect, useRef, useState, type CSSProperties } from 'react'
import { layout, nav, toast } from '@/adapters'
import AgentAnswer from '@/components/AgentAnswer'
import BasicAnswer from '@/components/BasicAnswer'
import Cover from '@/components/Cover'
import Icon from '@/components/Icon'
import { LessonContents, LessonReady, LessonSetup, LessonUnitCard } from '@/components/LessonFlow'
import Sheet from '@/components/Sheet'
import { usePageView } from '@/hooks/usePageView'
import { N_, useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { agentChat, agt, type AgentOut } from '@/services/agt'
import { ApiError, call as request, errorText } from '@/services/api'
import { askLift, basic, lastHome, TOPICS, type BasicHome, type BasicOut, type BasicQuery, type Topic } from '@/services/basic'
import { query as toQuery, type TitleBrief } from '@/services/games'
import { ops } from '@/services/ops'
import { scanAndOpen } from '@/services/scanOpen'
import { hasToken } from '@/services/session'
import { adopt, back, before, browsed, current as currentStep, following, move, next, queue, reached, started as begun, type Learning, type LessonPath, type Step, type UnitRow } from '@/services/lessonFlow'
import { openScore } from '@/services/score'
import { hasEntries, originalText, originText, ruleText, waitText } from '@/services/ruleText'
import { assistantName, keptChat, keptLesson, lessonKey, rules, takeRulePick, type RulePick, type FeedbackReason, type LessonUnit, type RuleEntry, type RuleGame, type RuleGames, type RuleMessage } from '@/services/rules'
import './index.scss'

interface Props {
  /** 店员速查：不显示叫店员按钮，文案改成给店员看的 */
  staff?: boolean
  /** 店员从某张桌进入时带上，默认选那张桌的桌游 */
  tableId?: string
  /** 从桌游详情进入时直接选中这款 */
  editionId?: string
  /** 选中后，新对话先问要不要开始初次教学 */
  learn?: boolean
  /** 进入后直接打开讲解里的这一章（结算分数页的"怎么算分"） */
  part?: UnitRow['kind']
  /** 结算分数页已选的人数，打开讲解时不用再选 */
  players?: number
  /** 进入后直接查这一类（首页气泡） */
  topic?: Topic
}

/**
 * 一问一答：规则回答、基础查询的结果，或门店助手的回答（S27a；agent 为 null 表示今天的额度用完了）。
 * 基础查询和门店助手的回答只留在本页，不保存。
 */
/** topic：点按钮查的，不经过门店助手；接着提问时要告诉后端（S30） */
type BasicTurn = { id: string; q: string; out?: BasicOut; topic?: Topic }
type AgentTurn = { id: string; q: string; agent: AgentOut | null }
/** 初次教学（S31）：问要不要开始、确认本桌情况、一个单元、开局前讲完了。内容固定，不保存在对话里 */
type LessonTurn = { id: string; lesson: { kind: 'offer' } | { kind: 'setup' } | { kind: 'unit'; unit: LessonUnit; step?: Step; skipped?: string[]; browse?: { back?: number; next?: string } } | { kind: 'ready'; path: LessonPath } }
type Turn = { id: string; rule: RuleMessage } | BasicTurn | AgentTurn | LessonTurn
const ruleTurn = (rule: RuleMessage): Turn => ({ id: rule.id, rule })
/** 正在看的单元：最后一条是讲解，或刚从它插问过一两句；聊远了就不算，免得什么都当成问这一步 */
const viewing = (items: Turn[]): string | undefined => {
  for (const x of items.slice(-3).reverse()) {
    if ('lesson' in x) return x.lesson.kind === 'unit' ? x.lesson.unit.id : undefined
    if (!('rule' in x)) return undefined
  }
  return undefined
}

/** 助手关闭规则问答、没登录或没入桌：只剩基础查询 */
const NO_RULES: RuleGames = { enabled: false, assistant_name: '', question_max_chars: 200, default_edition_id: null, missing: [], games: [] }

/** 这款没有写常问问题时用的通用问题 */
const STARTERS = [N_('怎样算获胜？'), N_('一个回合可以做什么？'), N_('游戏什么时候结束？')]

const REASONS: [FeedbackReason, string][] = [
  ['MISMATCH', N_('与规则书不符')],
  ['OFF_POINT', N_('未解答所问')],
  ['UNCLEAR', N_('表述不清')]
]

// 给顾客看的说法和字典不同的才写在这里，其余用字典
const NOTES: Partial<Record<RuleEntry['notes'][number]['kind'], string>> = {
  ERRATA: N_('官方勘误'),
  PITFALL: N_('易错提示'),
  UNCLEAR: N_('未明确之处')
}

const noteLabel = (kind: RuleEntry['notes'][number]['kind'], t: (s: string) => string) => {
  const own = NOTES[kind]
  return own ? t(own) : dictLabel('rul.patch_kind', kind)
}

type Panel = { kind: 'contents' } | { kind: 'menu' } | { kind: 'games' } | { kind: 'entries'; id: string } | { kind: 'reason'; id: string }

/**
 * 桌游助手对话：C-23 顾客端和 S-18 店员端共用。
 * 能问规则时（S24a §3a）开场是封面和值得留意的规则，回答先给结论；
 * 顾客还能做基础查询（S26），没入桌的人只有基础查询。
 */
export default function RulesChat({ staff = false, tableId, editionId, learn = false, part, players, topic }: Props) {
  const { t } = useT()
  // 首页刚取过、且只有基础查询时，不用等请求就能画出开场
  const [info, setInfo] = useState<RuleGames | undefined>(() => (!staff && lastHome()?.can_ask === false ? NO_RULES : undefined))
  const [failed, setFailed] = useState('')
  const [edition, setEdition] = useState<string>()
  const [home, setHome] = useState<BasicHome | undefined>(() => (staff ? undefined : lastHome()))
  const [items, setItems] = useState<Turn[]>([])
  /** 能不能自由提问（门店助手，S27a）：以服务端为准 */
  const [free, setFree] = useState(false)
  const [asking, setAsking] = useState('')
  /** 等了好几秒还没回答：说明为什么慢 */
  const [slow, setSlow] = useState(false)
  const [text, setText] = useState('')
  const [panel, setPanel] = useState<Panel>()
  /** 正在选桌游：输入框里打的是桌游名，上方列出库里的候选 */
  const [choosing, setChoosing] = useState(false)
  const [found, setFound] = useState<{ q: string; items: TitleBrief[] }>()
  const [opened, setOpened] = useState<Record<string, boolean>>({})
  const [entries, setEntries] = useState<Record<string, RuleEntry[]>>({})
  const [basis, setBasis] = useState('')
  const [called, setCalled] = useState<Record<string, boolean>>({})
  /** 初次教学的进度；为空表示没在学 */
  const [learning, setLearning] = useState<Learning>()
  const [turning, setTurning] = useState(false)
  /** 适合本桌的讲解目录：开场显示有几步、学到哪，目录弹层列出全部单元 */
  const [path, setPath] = useState<{ id: string; got: LessonPath }>()
  const [pathFailed, setPathFailed] = useState('')
  const partWanted = useRef(part)
  /** 选好人数后不从头教，而是回到原来要看的：目录，或目录里的一段 */
  const afterSetup = useRef<'contents' | ((units: UnitRow[]) => UnitRow | undefined)>()
  const session = useRef<string>()
  const current = useRef<string>()
  const started = useRef(false)
  /** 指定的桌游只在打开时用一次 */
  const wanted = useRef<RulePick | undefined>(editionId ? { edition: editionId, learn } : undefined)
  const [lift] = useState(askLift.take)
  /** 打开时内容还没取到：取到后自己淡入（否则跟着页面切换一起淡入） */
  const [late] = useState(!info)
  /** 已加载完的封面：加载完再淡入 */
  const [cover, setCover] = useState('')
  /** 正在取回上次的对话：先不显示开场，免得闪一下再换成对话 */
  const [restoring, setRestoring] = useState(false)
  /** 刚打开或刚换桌游：直接停在最后一问，不演示滚动过程 */
  const jump = useRef(true)
  const seq = useRef(0)

  const name = assistantName(info?.assistant_name || home?.assistant_name)
  usePageView(staff ? 'S-18' : 'C-23', undefined, undefined, name)
  const rulesOn = !!info?.enabled && info.games.length > 0
  const topics = staff ? [] : (home?.topics ?? [])
  const game = rulesOn ? info.games.find((g) => g.edition_id === edition) : undefined

  /** 能问规则的作品；顾客还不能问规则时为空，不标灰 */
  const ruled = rulesOn ? new Set(info.games.map((g) => g.title_id)) : undefined

  const lessonOf = (id: string) => lessonKey(id, staff ? tableId : undefined)
  const choose = (id: string, offer = false) => {
    setPanel(undefined)
    setChoosing(false)
    if (id === current.current) {
      if (offer) offerLesson()
      return
    }
    current.current = id
    const kept = keptChat.get(id)
    session.current = kept
    setEdition(id)
    setLearning(keptLesson.get(lessonOf(id)))
    setItems([])
    setAsking('')
    jump.current = true
    setRestoring(!!kept)
    if (!kept) {
      if (offer) offerLesson()
      return
    }
    rules
      .chat(kept)
      .then((c) => {
        if (current.current === id) setItems((xs) => [...c.messages.filter((m) => m.result).map(ruleTurn), ...xs.filter((x) => !('rule' in x))])
      })
      .catch(() => {
        // 换了账号或记录已清理：当作新对话
        keptChat.clear(id)
        if (current.current === id) session.current = undefined
      })
      .finally(() => {
        if (current.current !== id) return
        if (offer) offerLesson() // 旧对话已清理、没有内容时才会问
        setRestoring(false)
      })
  }

  /** 能不能问规则以服务端为准；没登录时不去取规则列表 */
  const fetchInfo = async (): Promise<RuleGames> => {
    agt
      .home()
      .then((h) => setFree(h.free_form))
      .catch(() => setFree(false))
    if (staff) return rules.games(tableId)
    const h = await basic.home()
    setHome(h)
    return h.can_ask && hasToken() ? rules.games(tableId) : NO_RULES
  }
  const load = () =>
    fetchInfo()
      .then((r) => {
        setInfo(r)
        setFailed('')
        if (!r.enabled || !r.games.length) {
          // 离桌或停用后不再显示规则对话，基础查询的内容留着
          current.current = session.current = undefined
          setEdition(undefined)
          setRestoring(false)
          setLearning(undefined)
          setItems((xs) => xs.filter((x) => !('rule' in x) && !('lesson' in x)))
        }
        const want = takeRulePick() ?? wanted.current
        wanted.current = undefined
        if (want && r.games.some((g) => g.edition_id === want.edition)) {
          choose(want.edition, want.learn && r.games.some((g) => g.edition_id === want.edition && g.has_lesson))
          return
        }
        if (current.current && r.games.some((g) => g.edition_id === current.current)) return
        // 桌上的 → 最近问过的（桌上没有登记时）→ 只有一款
        const recent = r.games.some((g) => g.at_table) ? undefined : keptChat.edition()
        const pick = [r.default_edition_id, recent, r.games.length === 1 ? r.games[0].edition_id : undefined].find(
          (id) => id && r.games.some((g) => g.edition_id === id)
        )
        if (pick) choose(pick)
      })
      .then(() => {
        if (started.current || staff || !topic || !TOPICS[topic]) return
        started.current = true
        setChoosing(topic === 'GAMES')
        look({ topic }, t(TOPICS[topic].ask))
      })
      .catch((e) => setFailed(errorText(e)))
  useDidShow(() => {
    load()
  })
  useEffect(() => {
    setSlow(false)
    if (!asking) return
    const timer = setTimeout(() => setSlow(true), 6000)
    return () => clearTimeout(timer)
  }, [asking])
  // 最后一问停在最上面：打开时先看到问了什么，新回答从头读起
  const turns = items.length + (asking ? 1 : 0)
  const lastId = items[items.length - 1]?.id
  useEffect(() => {
    if (!turns || restoring) return
    layout.scrollTo(turns > 1 ? '#rules-last' : undefined, !jump.current)
    jump.current = false
  }, [turns, lastId, restoring])

  const shown = panel?.kind === 'entries' ? entries[panel.id] : undefined
  const firstMarked = shown?.findIndex((e) => e.segments.some((s) => s.marked)) ?? -1
  // 打开规则条目时滚到依据那一句；要等内容排好版再告诉滚动容器
  useEffect(() => {
    if (!shown) return setBasis('')
    const timer = setTimeout(() => setBasis('rules-basis'), 100)
    return () => clearTimeout(timer)
  }, [shown])

  /** 查一次基础查询并作为新的一问显示；返回 false 表示这句话该交给规则问答 */
  const look = async (query: BasicQuery, q: string): Promise<boolean> => {
    let out: BasicOut | undefined
    try {
      out = await basic.query(query)
      if (out.kind === 'ASK_RULES') return false
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 429)) throw e // 429：没有 out，显示"查询过于频繁"
    }
    setItems((xs) => [...xs, { id: `basic-${++seq.current}`, q, out, topic: out && query.topic ? query.topic : undefined }])
    return true
  }
  const ask = async (kind: Topic, q = t(TOPICS[kind].ask)) => {
    if (asking) return
    setChoosing(kind === 'GAMES')
    setAsking(q)
    try {
      await look({ topic: kind }, q)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setAsking('')
    }
  }
  /** 门店助手卡片里改条件、换一批：作为新的一问显示，不改原来的回答 */
  const refineAgent = async (_id: string, query: BasicQuery) => {
    try {
      const out = await basic.query(query)
      setItems((xs) => [...xs, { id: `basic-${++seq.current}`, q: t(TOPICS.GAMES.ask), out, topic: 'GAMES' }])
    } catch (e) {
      toast(errorText(e))
    }
  }
  const refine = async (id: string, query: BasicQuery) => {
    try {
      const out = await basic.query(query)
      setItems((xs) => xs.map((x) => (x.id === id && !('rule' in x) && !('lesson' in x) ? { ...x, out } : x)))
    } catch (e) {
      toast(errorText(e))
    }
  }

  /** 按名字在桌游库里找；能问规则的排前面 */
  const findTitles = async (q: string) => {
    const hits = (await request<TitleBrief[]>('/api/v1/gam/titles' + toQuery({ q }))).filter((x) => x.kind !== 'EXPANSION')
    return ruled ? [...hits.filter((x) => ruled.has(x.id)), ...hits.filter((x) => !ruled.has(x.id))] : hits
  }
  const openTitle = (x: TitleBrief) => {
    setText('')
    nav.to(`${ROUTES.customer.C03Game}?id=${x.id}`)
  }
  // 停一下再找，不是每个字都发请求
  useEffect(() => {
    const q = text.trim()
    if (!choosing || !q) return setFound(undefined)
    let live = true
    const timer = setTimeout(() => {
      findTitles(q)
        .then((hits) => live && setFound({ q, items: hits }))
        .catch(() => undefined)
    }, 250)
    return () => {
      live = false
      clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [choosing, text])

  /** 一句话交给后端分流（S27a）：基础查询、规则问答或门店助手，按返回的 route 显示 */
  const send = async (raw: string) => {
    const question = raw.trim()
    if (!question || asking) return
    // 店员还没选桌游、又不能自由提问：先选桌游。顾客照样能做基础查询
    if (!game && !free && staff) return
    if (choosing) {
      // 只有一款对得上就打开；有几款时让人点；一款都没有，按普通的一句话处理（例如"4 个人一小时"）
      const hits = found?.q === question ? found.items : await findTitles(question).catch(() => [])
      if (hits.length === 1) return openTitle(hits[0])
      if (hits.length) return setFound({ q: question, items: hits })
      setChoosing(false)
    }
    const id = game?.edition_id
    const mine = () => !id || current.current === id
    setText('')
    setAsking(question)
    const prev = items[items.length - 1]
    const last_topic = prev && 'topic' in prev ? prev.topic : undefined
    try {
      const unit_id = viewing(items) ?? null
      const lesson = learning || unit_id ? { ...(learning ? where(learning) : {}), unit_id } : undefined
      const out = await agt.turn({
        lesson, text: question, chat_id: agentChat.touch(id, !items.length), last_topic, edition_id: id, rule_session_id: id ? session.current : undefined, table_id: staff ? tableId : undefined })
      if (!mine()) return
      const key = `turn-${++seq.current}`
      if (out.route === 'RULE' && out.rule && id) {
        keptChat.set(id, out.rule.session_id)
        session.current = out.rule.session_id
        const m = out.rule
        setItems((xs) => [...xs, ruleTurn(m)])
      } else if (out.route === 'AGENT' && out.agent) {
        const a = out.agent
        setItems((xs) => [...xs, { id: key, q: question, agent: a }])
      } else if (out.route === 'LIMIT') {
        setItems((xs) => [...xs, { id: key, q: question, agent: null }])
      } else if (out.basic?.kind === 'ASK_RULES') {
        // 还没选桌游，或刚入桌、页面还没更新：问题留给本人再发
        if (rulesOn && !id) toast(t('先选一款桌游，再问规则'))
        else await load()
        setText((now) => now || question)
      } else {
        const b = out.basic ?? undefined
        setItems((xs) => [...xs, { id: key, q: question, out: b }])
      }
    } catch (e) {
      if (e instanceof ApiError && e.code === 'RUL_BASIC_TOO_MANY') {
        setItems((xs) => [...xs, { id: `turn-${++seq.current}`, q: question }]) // 显示"查询过于频繁"
        return
      }
      toast(errorText(e))
      if (mine()) setText((now) => now || question) // 没问成，问题留在输入框里
      if (e instanceof ApiError && e.code === 'RUL_NOT_SEATED') load() // 已经离桌：换成只有基础查询
    } finally {
      if (mine()) setAsking('')
    }
  }
  const where = (me: Learning) => ({ players: me.players ?? null, exts: me.exts ?? null, role: me.role ?? null })
  const keep = (id: string, me: Learning) => {
    keptLesson.set(lessonOf(id), me)
    setLearning(me)
  }
  const addLesson = (lesson: LessonTurn['lesson']) => setItems((xs) => [...xs, { id: `lesson-${++seq.current}`, lesson }])
  /** 从桌游详情点"规则教学"过来：新对话先问要不要开始，不点也能直接提问；已经聊过的接着聊，不再问 */
  const offerLesson = () => setItems((xs) => (xs.length ? xs : [{ id: `lesson-${++seq.current}`, lesson: { kind: 'offer' } }]))
  /** 确认人数、扩展和角色；已经在学的保留进度 */
  const setupLesson = () => {
    if (turning || asking) return
    afterSetup.current = undefined
    addLesson({ kind: 'setup' })
  }
  /** 学过还想完整再学一遍：清掉进度，重新选人数 */
  const relearn = () => {
    const id = game?.edition_id
    if (!id || turning || asking) return
    keptLesson.clear(lessonOf(id))
    setLearning(undefined)
    setupLesson()
  }
  /** 初次教学的每一步都重新取目录：内容改过、单元删掉时能接上，不从头开始 */
  /** browse：从目录打开一段，不改变学到第几步 */
  const go = async (was: Learning, pick: (units: UnitRow[], me: Learning) => Step | UnitRow | undefined, browse = false) => {
    const id = game?.edition_id
    if (!id || turning || asking) return
    setTurning(true)
    const at = { ...where(was), table_id: staff ? tableId : undefined }
    try {
      const fresh = await rules.lessonPath(id, { ...at, seen: was.seen })
      if (current.current !== id) return
      setPath({ id, got: fresh })
      if (!fresh.ready || !fresh.units.length) {
        // 讲解撤下了，或这种人数不能学
        afterSetup.current = browse ? (pick as (units: UnitRow[]) => UnitRow | undefined) : undefined
        return addLesson({ kind: 'setup' })
      }
      const me = adopt(was, fresh.units)
      const got = pick(fresh.units, me)
      if (browse) {
        if (!got) return toast(t('这部分请店员讲'))
        const unit = await rules.lessonUnit(id, (got as UnitRow).id, at)
        if (current.current !== id) return
        keep(id, browsed(me, unit))
        return addLesson({ kind: 'unit', unit, browse: { back: reached(fresh.units, me)?.n, next: following(fresh.units, unit.id)?.id } })
      }
      if (!got) {
        keep(id, { ...me, at: undefined })
        return addLesson({ kind: 'ready', path: fresh })
      }
      const step = 'unit' in got ? got : undefined
      const unit = await rules.lessonUnit(id, step ? step.unit.id : (got as UnitRow).id, at)
      if (current.current !== id) return
      keep(id, { ...me, begun: true, at: unit.id, seen: { ...me.seen, [unit.id]: unit.rev } })
      addLesson({ kind: 'unit', unit, step, skipped: step && before(fresh.units, unit.id).map((u) => u.title) })
    } catch (e) {
      toast(errorText(e))
      if (e instanceof ApiError && (e.status === 404 || e.status === 403)) {
        // 讲解撤下了，或已经离桌：不再显示回到教学
        keptLesson.clear(lessonOf(id))
        if (current.current === id) setLearning(undefined)
        load()
      }
    } finally {
      setTurning(false)
    }
  }
  /** 目录跟着人数、扩展、角色变；取不到只影响目录和步数，不影响提问 */
  const pathKey = JSON.stringify(learning && where(learning))
  const loadPath = () => {
    const id = game?.edition_id
    if (!id || !game?.has_lesson) return
    setPathFailed('')
    rules
      .lessonPath(id, { ...(learning ? { ...where(learning), seen: learning.seen } : {}), table_id: staff ? tableId : undefined })
      .then((got) => current.current === id && setPath({ id, got }))
      .catch((e) => current.current === id && setPathFailed(errorText(e)))
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(loadPath, [game?.edition_id, game?.has_lesson, pathKey])
  const openContents = () => {
    if (turning || asking) return
    setPanel({ kind: 'contents' })
    if (pathFailed) loadPath()
  }
  /** 从目录打开一段：学到第几步不变，看完能回去 */
  const browse = (pick: (units: UnitRow[]) => UnitRow | undefined) => {
    setPanel(undefined)
    void go(learning ?? { seen: {}, players }, pick, true)
  }
  const wantPart = !!game?.has_lesson && !restoring
  useEffect(() => {
    const kind = partWanted.current
    if (!kind || !wantPart) return
    partWanted.current = undefined
    browse((units) => units.find((u) => u.kind === kind && u.available))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantPart])
  /** 回答附的“看这一步的讲解”：没在学时按桌上的登记 */
  const openUnit = async (unitId: string) => {
    const id = game?.edition_id
    if (!id || turning || asking) return
    setTurning(true)
    try {
      const unit = await rules.lessonUnit(id, unitId, { ...(learning ? where(learning) : {}), table_id: staff ? tableId : undefined })
      if (current.current === id) addLesson({ kind: 'unit', unit })
    } catch (e) {
      toast(errorText(e))
    } finally {
      setTurning(false)
    }
  }
  const unitEvent = (unit: LessonUnit, event: 'EXAMPLE' | 'STAFF') => {
    // 只是统计，失败不影响学习
    if (game) rules.lessonEvent(game.edition_id, unit.id, { ...(learning ? where(learning) : {}), table_id: staff ? tableId : undefined }, event).catch(() => undefined)
  }
  /** 请店员教学，带上桌游和学到哪一步，店员能接着讲 */
  const callTeach = async (key: string, unit?: LessonUnit) => {
    if (called[key] || !game) return
    setCalled((c) => ({ ...c, [key]: true }))
    try {
      const r = await ops.call('TEACH', undefined, [game.name, unit?.title].filter(Boolean).join(' · '))
      toast(r.existing ? t('已在处理，请稍候') : t('已通知店员'))
      if (unit) unitEvent(unit, 'STAFF')
    } catch (e) {
      setCalled((c) => ({ ...c, [key]: false }))
      toast(errorText(e))
    }
  }
  const restart = () => {
    if (edition) {
      keptChat.clear(edition)
      keptLesson.clear(lessonOf(edition))
    }
    agentChat.clear(edition)
    setLearning(undefined)
    session.current = undefined
    setItems([])
    setPanel(undefined)
  }
  const rate = async (m: RuleMessage, helpful: boolean, reason?: FeedbackReason) => {
    try {
      if (m.helpful !== helpful || (reason && m.feedback_reason !== reason)) {
        const saved = await rules.feedback(m.id, helpful, reason)
        setItems((xs) => xs.map((x) => (x.id === saved.id ? ruleTurn(saved) : x)))
      }
      if (helpful) toast(t('感谢反馈'))
      else setPanel({ kind: 'reason', id: m.id })
    } catch (e) {
      toast(errorText(e))
    }
  }
  const callStaff = async (m: RuleMessage, type: 'RULES' | 'TEACH') => {
    if (called[m.id]) return
    setCalled((c) => ({ ...c, [m.id]: true }))
    try {
      const r = await ops.call(type, undefined, type === 'TEACH' ? game?.name : undefined)
      toast(r.existing ? t('已在处理，请稍候') : t('已通知店员'))
    } catch (e) {
      setCalled((c) => ({ ...c, [m.id]: false }))
      toast(errorText(e))
    }
  }
  const showEntries = async (m: RuleMessage) => {
    setPanel({ kind: 'entries', id: m.id })
    if (entries[m.id]) return
    try {
      const got = await rules.entries(m.id)
      setEntries((x) => ({ ...x, [m.id]: got }))
    } catch (e) {
      setPanel(undefined)
      toast(errorText(e))
    }
  }

  // 门店助手能自由提问时（S27a / S27c），没有规则书也让人提问
  if (info && !rulesOn && !topics.length && !free)
    return (
      <View className='page rules'>
        <View className='rules__none rules__body'>
          <Icon name='book' size={56} />
          <Text>{!info.enabled && !staff ? t('入桌后可在此查询规则') : t('暂无可查询的桌游规则')}</Text>
        </View>
      </View>
    )

  const gameRow = (g: RuleGame) => (
    <View key={g.edition_id} className='list__row' onClick={() => choose(g.edition_id)}>
      <Cover name={g.name} url={g.cover_url} />
      <View className='list__main'>
        <Text className='list__title'>{g.name}</Text>
        <Text className='muted'>{t('规则书 {{version}} 版', { version: g.rulebook_version })}</Text>
      </View>
      {g.at_table && <Text className='tag tag--brand'>{t('本桌')}</Text>}
      {g.edition_id === edition && <Icon name='check' size={36} className='rules__on' />}
    </View>
  )
  const links = (qs: string[]) =>
    qs.map((q) => (
      <View key={q} className='rules__link' onClick={() => send(q)}>
        <Text>{q}</Text>
        <Icon name='slant' size={30} />
      </View>
    ))
  const callButton = (m: RuleMessage, type: 'RULES' | 'TEACH', minor = false) => (
    <View className={`btn btn--small ${minor ? 'btn--ghost' : 'btn--primary'} ${called[m.id] ? 'btn--disabled' : ''}`} onClick={() => callStaff(m, type)}>
      {called[m.id] ? t('已通知店员') : type === 'TEACH' ? t('请店员教学') : t('请店员协助')}
    </View>
  )

  const entriesButton = (m: RuleMessage) => (
    <View className='btn btn--small btn--ghost rules__entry-btn' onClick={() => showEntries(m)}>
      {m.cites.length > 1 ? t('规则条目 · {{first}}等 {{n}} 处', { first: m.cites[0], n: m.cites.length }) : t('规则条目 · {{first}}', { first: m.cites[0] })}
    </View>
  )
  /** 门店助手里的规则卡片：能打开原文；没有答案时顾客能叫店员 */
  const ruleOps = (m: RuleMessage) => {
    const call = !staff && !!m.suggest_ticket
    if (!call && !hasEntries(m)) return null
    return (
      <View className='rules__ops'>
        {call && callButton(m, m.suggest_ticket!)}
        {hasEntries(m) && entriesButton(m)}
      </View>
    )
  }
  const [waiting, why] = waitText(!!game, slow)

  const empty = !items.length && !asking
  const marked = panel?.kind === 'reason' ? items.flatMap((x) => ('rule' in x && x.id === panel.id ? [x.rule] : []))[0] : undefined
  const isLast = (i: number) => !asking && i > 0 && i === items.length - 1
  const basicTurn = (x: BasicTurn, last: boolean) => (
    <View className={`rules__turn basic ${last ? 'rules__turn--last' : ''}`}>
      <View className='rules__q'>
        <Text>{x.q}</Text>
      </View>
      {x.out ? (
        <BasicAnswer out={x.out} topics={topics} onAsk={(kind) => ask(kind)} onRefine={(q) => refine(x.id, q)} ruled={ruled} />
      ) : (
        <>
          <Text className='rules__conclusion'>{t('查询过于频繁')}</Text>
          <Text className='rules__text'>{t('请一分钟后再试。')}</Text>
        </>
      )}
    </View>
  )

  const agentTurn = (x: AgentTurn, last: boolean) => (
    <View className={`rules__turn basic ${last ? 'rules__turn--last' : ''}`}>
      <View className='rules__q'>
        <Text>{x.q}</Text>
      </View>
      {x.agent ? (
        <AgentAnswer out={x.agent} staff={staff} ruleOps={ruleOps} topics={topics} onAsk={(kind) => ask(kind)} onRefine={(q) => refineAgent(x.id, q)} />
      ) : (
        <>
          <Text className='rules__conclusion'>{t('今天的助手额度用完了')}</Text>
          <Text className='rules__text'>{t('空桌、价格等基础查询仍可使用；其他问题请找店员。')}</Text>
        </>
      )}
    </View>
  )

  const lessonTurn = (x: LessonTurn, last: boolean, live: boolean) => {
    const l = x.lesson
    const me = learning
    const teach = staff ? undefined : (unit?: LessonUnit) => callTeach(unit ? `unit-${unit.id}` : x.id, unit)
    return (
      <View className={`rules__turn ${last ? 'rules__turn--last' : ''}`}>
        {l.kind === 'offer' && game && (
          <>
            <Text className='rules__conclusion'>{t('要开始《{{name}}》的初次教学吗？', { name: game.name })}</Text>
            <Text className='rules__text'>{t('从头一步步讲怎么玩。想直接问规则，在下面输入就行。')}</Text>
            {live && (
              <View className='rules__ops'>
                <View className={`btn btn--primary btn--small ${turning ? 'btn--disabled' : ''}`} onClick={() => (resume ? goOn(resume) : setupLesson())}>
                  {resume ? resumeText(resume) : t('开始教学')}
                </View>
              </View>
            )}
          </>
        )}
        {l.kind === 'setup' && game && (
          <>
            <Text className='rules__conclusion'>{t('初次教学')}</Text>
            {live ? (
              <LessonSetup
                editionId={game.edition_id}
                tableId={staff ? tableId : undefined}
                staff={staff}
                me={me ?? { seen: {} }}
                onStart={(now) => {
                  const then = afterSetup.current
                  afterSetup.current = undefined
                  if (!then) return void go(now, next)
                  if (then !== 'contents') return void go(now, then, true)
                  keep(game.edition_id, now)
                  setPanel({ kind: 'contents' })
                }}
                onCall={teach && (() => void teach())}
                called={called[x.id]}
              />
            ) : (
              <Text className='rules__text'>{t('已选好，接着往下看')}</Text>
            )}
          </>
        )}
        {l.kind === 'unit' && (
          <LessonUnitCard
            unit={l.unit}
            n={l.step?.n}
            total={l.step?.total}
            updated={l.step?.updated}
            skipped={l.skipped}
            live={live}
            busy={turning}
            onBack={studying && !l.step && !l.browse ? () => void go(studying, back) : undefined}
            walked={me?.at === l.unit.id}
            onExample={() => unitEvent(l.unit, 'EXAMPLE')}
            onCall={teach && (() => void teach(l.unit))}
            called={called[`unit-${l.unit.id}`]}
          />
        )}
        {l.kind === 'ready' && (
          <LessonReady
            units={l.path.units}
            hasRoles={l.path.roles.length > 0}
            me={me ?? { seen: {} }}
            live={live && !!me}
            busy={turning}
            onOpen={(u) => me && void go(me, (units) => units.find((y) => y.id === u.id && y.available))}
            onSkip={(u) => me && game && keep(game.edition_id, { ...me, skipped: u.rev })}
            onSetup={setupLesson}
          />
        )}
      </View>
    )
  }
  const explainButton = (m: RuleMessage) =>
    m.explain &&
    game?.has_lesson && (
      <View className={`btn btn--small btn--ghost ${turning ? 'btn--disabled' : ''}`} onClick={() => void openUnit(m.explain!.id)}>
        {t('看这一步的讲解')}
      </View>
    )

  const hero = !!game && empty
  const askable = info ? !!game || !rulesOn || free || !staff : !staff
  // 顾客换桌游就是"选桌游"：看推荐，或打名字从库里选；店员只在有资料的几款里换
  const swappable = !staff || (info?.games.length ?? 0) > 1
  const swap = () => (staff ? setPanel({ kind: 'games' }) : topics.includes('GAMES') ? !choosing && void ask('GAMES') : setChoosing(true))
  const atTable = rulesOn ? info.games.filter((g) => g.at_table) : []
  // 输入框上面的气泡：还没问过、页面上也没列出来的问题；对话开始后才推荐规则问题（开场已经列了）
  const bare = (q: string) => q.replace(/[?？]+$/, '') // 后端存的问题里问号可能变成半角
  const seen = new Set(items.map((x) => bare('rule' in x ? x.rule.question : 'lesson' in x ? '' : x.q)))
  const lastTurn = items[items.length - 1]
  const listed = lastTurn && 'rule' in lastTurn ? lastTurn.rule.related : []
  const starters = game && !empty ? (game.starters.length ? game.starters : STARTERS.map((q) => t(q))) : []
  // 插问过、或离开再回来：第一个气泡回到刚才那一步（最后一条就是讲解时，下面已有按钮）
  const offering = !!lastTurn && 'lesson' in lastTurn && lastTurn.lesson.kind === 'offer'
  /** 真的在学；只翻过目录的还是显示"初次教学" */
  const studying = learning && begun(learning) ? learning : undefined
  const resume = game?.has_lesson && studying && (offering || !(lastTurn && 'lesson' in lastTurn)) ? studying : undefined
  const resumeText = (me: Learning) => (me.at ? t('回到刚才那一步') : t('回到初次教学'))
  const goOn = (me: Learning) => void go(me, (units, now) => (now.at ? currentStep(units, now) : next(units, now)))
  // 还没开始学：对话开始后入口移到第一个气泡；这条回答下面已有同样的按钮时不重复
  const offered = !!lastTurn && ('lesson' in lastTurn || ('rule' in lastTurn && lastTurn.rule.result === 'TEACH'))
  // 说了"开始初次教学"：回答就是问要不要开始，气泡不再重复
  const wantsTeach = !!game?.has_lesson && !!lastTurn && 'rule' in lastTurn && lastTurn.rule.result === 'TEACH'
  const canLearn = !!game?.has_lesson && !studying && !empty && !offered
  const tips =
    !info || restoring || (!game && empty)
      ? []
      : [
          ...(resume && !offering && !wantsTeach ? [{ text: resumeText(resume), go: () => goOn(resume) }] : []),
          ...(canLearn ? [{ text: t('初次教学'), go: () => void setupLesson() }] : []),
          ...(game?.has_lesson && !empty ? [{ text: t('章节目录'), go: openContents }] : []),
          ...(game?.has_sheet && !empty ? [{ text: t('结算分数'), go: () => openScore(game.edition_id, staff, tableId) }] : []),
          ...starters
            .filter((q) => !seen.has(bare(q)) && !listed.includes(q))
            .slice(0, 3)
            .map((q) => ({ text: q, go: () => void send(q) })),
          ...topics
            .filter((x) => !(home?.seated && x === 'TABLES') && !(choosing && x === 'GAMES'))
            .map((x) => ({ topic: x, text: t(home?.seated && x === 'GAMES' ? N_('换一款玩') : TOPICS[x].ask) }))
            .filter((x) => !seen.has(bare(x.text)))
            .map((x) => ({ text: x.text, go: () => void ask(x.topic, x.text) }))
        ]
  // 正在一步步学：输入框上面换成"继续""上一步"，正文再长也点得到
  const stepping = learning && !asking && lastTurn && 'lesson' in lastTurn && lastTurn.lesson.kind === 'unit' && lastTurn.lesson.step ? lastTurn.lesson : undefined
  const looking = !asking && lastTurn && 'lesson' in lastTurn && lastTurn.lesson.kind === 'unit' ? lastTurn.lesson.browse : undefined
  const units = path && path.id === game?.edition_id && path.got.ready ? path.got.units : []
  const steps = queue(units).length
  const now = learning && reached(units, learning)
  const turnPage = (by: 1 | -1) => stepping && learning && void go(learning, (list, at2) => move(list, at2, stepping.unit.id, by))
  const morph = lift && ({ '--ask-lift': `${lift.bottom}px`, '--ask-x': `${lift.left}px`, '--ask-w': `${lift.width}px` } as CSSProperties)
  const forRules = info ? !!game : !!home?.can_ask

  return (
    <View className={`page rules ${lift ? 'rules--morph' : ''} ${game ? 'rules--game' : ''} ${stepping || looking || tips.length ? 'rules--tips' : ''}`} style={morph}>
      {game && !empty && (
        <View className='rules__more' aria-label={t('更多')} onClick={() => setPanel({ kind: 'menu' })}>
          <Icon name='more' size={44} />
        </View>
      )}

      {!hero && <View className='rules__fade rules__fade--top' />}
      {!info && (
        <View className='rules__loading' onClick={() => failed && load()}>
          <Text className='muted'>{failed ? t('{{error}}，点这里重试', { error: failed }) : t('加载中…')}</Text>
        </View>
      )}
      {info && !restoring && (
        <View className={`rules__body ${hero ? 'rules__body--hero' : ''} ${late ? 'rules__body--late' : ''}`}>
          {/* 顾客没选桌游时，入桌前后是同一个开场 */}
          {!game && empty && !(staff && rulesOn) && (
            <View>
              {atTable.length > 0 && (
                <>
                  <Text className='rules__title'>{t('本桌桌游')}</Text>
                  {atTable.map(gameRow)}
                </>
              )}
              <Text className='rules__title'>{t('想了解什么')}</Text>
              {topics.filter((x) => !(home?.seated && x === 'TABLES')).map((x) => (
                <View key={x} className='list__row' onClick={() => ask(x)}>
                  <View className='rules__topic'>
                    <Icon name={TOPICS[x].icon} size={40} />
                  </View>
                  <View className='list__main'>
                    <Text className='rules__topic-name'>{t(TOPICS[x].name)}</Text>
                    <Text className='muted'>{t(TOPICS[x].hint)}</Text>
                  </View>
                  <Icon name='chev' size={32} className='rules__topic-go' />
                </View>
              ))}
              {staff ? (
                <Text className='rules__tip'>{t('可以问桌况、工单、待归位；有报表权限的还能问经营情况')}</Text>
              ) : (
                !home?.seated && !rulesOn && (
                  <View className='rules__locked'>
                    <Text className='rules__locked-title'>{t('入桌后可查询规则')}</Text>
                    <Text className='muted'>{t('到店后由店员开台，再扫桌码或碰桌上的 NFC 确认入桌。')}</Text>
                    <View className='btn btn--primary btn--small' onClick={() => void scanAndOpen(false)}>
                      <Icon name='scan' size={32} />
                      {t('扫桌码入桌')}
                    </View>
                  </View>
                )
              )}
            </View>
          )}

          {staff && rulesOn && !game && (
            <View className='rules__choose'>
              <Text className='rules__title'>{t('选择桌游')}</Text>
              {info.games.map(gameRow)}
            </View>
          )}

          {game && empty && (
            <View>
              <View className='rules__hero'>
                {game.cover_url && (
                  <Image
                    className={`rules__cover ${cover === game.cover_url ? 'rules__cover--on' : ''}`}
                    src={game.cover_url}
                    mode='aspectFill'
                    onLoad={() => setCover(game.cover_url ?? '')}
                    onError={() => setCover('')}
                  />
                )}
                <View className='rules__plate'>
                  <View className='rules__plate-main'>
                    <Text className='rules__name'>{game.name}</Text>
                    <Text className='rules__version'>{t('规则书 {{version}} 版', { version: game.rulebook_version })}</Text>
                  </View>
                </View>
              </View>
              {game.has_lesson && (
                <View className={`rules__learn ${turning ? 'lesson__off' : ''}`} onClick={() => (learning && now ? goOn(learning) : setupLesson())}>
                  <View className='rules__learn-main'>
                    <Text className='rules__learn-title'>{now ? t('继续学习') : t('初次教学')}</Text>
                    <Text className='rules__learn-sub'>
                      {now ? t('学到第 {{a}} 步，共 {{b}} 步', { a: now.n, b: now.total }) : steps ? t('共 {{n}} 步，从布置讲到结算', { n: steps }) : t('从头一步步讲怎么玩')}
                    </Text>
                    {now && (
                      <View className='rules__progress'>
                        <View style={{ width: `${(now.n / now.total) * 100}%` }} />
                      </View>
                    )}
                  </View>
                  <View className='rules__learn-go'>
                    <Icon name='play' size={40} />
                  </View>
                </View>
              )}
              {(game.has_lesson || game.has_sheet) && (
                <View className='rules__quick'>
                  {game.has_lesson && (
                    <View className='rules__quick-item' onClick={openContents}>
                      <Icon name='list' size={36} />
                      <Text>{t('章节目录')}</Text>
                    </View>
                  )}
                  {game.has_sheet && (
                    <View className='rules__quick-item' onClick={() => openScore(game.edition_id, staff, tableId)}>
                      <Icon name='chart' size={36} />
                      <Text>{t('结算分数')}</Text>
                    </View>
                  )}
                </View>
              )}
              <Text className='rules__label'>{game.starters.length ? t('值得留意') : t('常见问题')}</Text>
              {links(game.starters.length ? game.starters : STARTERS.map((s) => t(s)))}
            </View>
          )}
          {empty && !staff && info.missing.length > 0 && (
            <Text className='rules__missing'>
              {t('暂无{{names}}的规则资料，可请店员讲解。', { names: info.missing.map((n) => t('《{{name}}》', { name: n })).join(t('、')) })}
            </Text>
          )}

          {items.map((x, i) => {
            const last = isLast(i)
            if ('agent' in x)
              return (
                <Fragment key={x.id}>
                  {last && <View id='rules-last' className='rules__anchor' />}
                  {agentTurn(x, last)}
                </Fragment>
              )
            if ('lesson' in x)
              return (
                <Fragment key={x.id}>
                  {last && <View id='rules-last' className='rules__anchor' />}
                  {lessonTurn(x, last, i === items.length - 1 && !asking)}
                </Fragment>
              )
            if (!('rule' in x))
              return (
                <Fragment key={x.id}>
                  {last && <View id='rules-last' className='rules__anchor' />}
                  {basicTurn(x as BasicTurn, last)}
                </Fragment>
              )
            const m = x.rule
            // 要完整教学、又有讲解：直接问要不要开始，和从详情页点"规则教学"一样
            const teach = m.result === 'TEACH' && !!game?.has_lesson
            const said = teach
              ? { fixed: true, title: t('要开始《{{name}}》的初次教学吗？', { name: game.name }), text: t('从头一步步讲怎么玩。想直接问规则，在下面输入就行。') }
              : ruleText(m, staff)
            return (
              <Fragment key={m.id}>
                {last && <View id='rules-last' className='rules__anchor' />}
                <View className={`rules__turn ${last ? 'rules__turn--last' : ''}`}>
                  <View className='rules__q'>
                    <Text>{m.question}</Text>
                  </View>
                  <Text className='rules__conclusion' userSelect>
                    {said.title}
                  </Text>
                  <Text className='rules__text' userSelect>
                    {said.text}
                  </Text>
                  {opened[m.id] && (
                    <View className='rules__details'>
                      {m.details.map((d) => (
                        <View key={d.label} className='rules__detail'>
                          <Text className='rules__detail-label'>{d.label}</Text>
                          <Text userSelect>{d.text}</Text>
                        </View>
                      ))}
                    </View>
                  )}
                  {m.inferred && <Text className='rules__infer'>{t('含推算所得的数字，请对照规则书确认。')}</Text>}
                  {said.fixed
                    ? ((!staff && m.suggest_ticket) || hasEntries(m) || teach) && (
                      <View className='rules__ops'>
                        {teach && (
                          <View className={`btn btn--small btn--primary ${turning ? 'btn--disabled' : ''}`} onClick={() => (studying ? goOn(studying) : setupLesson())}>
                            {studying ? resumeText(studying) : t('开始教学')}
                          </View>
                        )}
                        {teach && studying && (
                          <View className={`btn btn--small btn--ghost ${turning ? 'btn--disabled' : ''}`} onClick={relearn}>
                            {t('从头学')}
                          </View>
                        )}
                        {!staff && m.suggest_ticket && callButton(m, m.suggest_ticket, teach)}
                        {hasEntries(m) && entriesButton(m)}
                      </View>
                    )
                    : (
                      <View className='rules__ops'>
                        {m.details.length > 0 && (
                          <View className={`btn btn--small ${opened[m.id] ? 'btn--ghost' : 'btn--primary'}`} onClick={() => setOpened((o) => ({ ...o, [m.id]: !o[m.id] }))}>
                            {opened[m.id] ? t('收起详解') : t('查看详解')}
                          </View>
                        )}
                        {hasEntries(m) && entriesButton(m)}
                        {explainButton(m)}
                        <View className='rules__rate'>
                          <View className={m.helpful === true ? 'rules__rate--on' : ''} aria-label={t('回答有用')} onClick={() => rate(m, true)}>
                            <Icon name='thumb' size={34} />
                          </View>
                          <View className={`rules__rate-down ${m.helpful === false ? 'rules__rate--on' : ''}`} aria-label={t('回答有误')} onClick={() => rate(m, false)}>
                            <Icon name='thumb' size={34} />
                          </View>
                        </View>
                      </View>
                    )}
                  {i === items.length - 1 && !asking && m.related.length > 0 && (
                    <View className='rules__related'>
                      <Text className='rules__label'>{t('相关规则')}</Text>
                      {links(m.related)}
                    </View>
                  )}
                </View>
              </Fragment>
            )
          })}
          {asking && items.length > 0 && <View id='rules-last' className='rules__anchor' />}
          {asking && (
            <View className={`rules__turn ${items.length ? 'rules__turn--last' : ''}`}>
              <View className='rules__q'>
                <Text>{asking}</Text>
              </View>
              <View className='rules__wait'>
                <View className='rules__dot' />
                <View className='rules__dot' />
                <View className='rules__dot' />
                <Text>{waiting}</Text>
              </View>
              {why && <Text className='rules__wait-more'>{why}</Text>}
            </View>
          )}

          {game && <Text className='rules__tip'>{topics.length ? t('规则回答由 AI 生成，以规则书为准；请勿输入个人信息') : t('内容由 AI 生成，以规则书为准；请勿输入个人信息')}</Text>}
        </View>
      )}

      {askable && (
        <>
          <View className='rules__fade' />
          {/* 输入框自己就是一个控件，直接浮在页面底部，外面没有底栏 */}
          <View className='rules__ask'>
            {stepping?.step && (
              <View className='rules__steps'>
                {stepping.step.n > 1 && (
                  <View className={`rules__round rules__round--back ${turning ? 'btn--disabled' : ''}`} aria-label={t('上一步')} onClick={() => turnPage(-1)}>
                    <Icon name='chev' size={40} />
                  </View>
                )}
                <View className='rules__toc' aria-label={t('章节目录')} onClick={openContents}>
                  <Icon name='list' size={36} />
                  <Text>
                    {stepping.step.n} / {stepping.step.total}
                  </Text>
                </View>
                <View className={`btn btn--primary ${turning ? 'btn--disabled' : ''}`} onClick={() => turnPage(1)}>
                  {stepping.step.n === stepping.step.total ? t('讲完了') : t('继续')}
                </View>
              </View>
            )}
            {looking && (
              <View className='rules__steps'>
                <View className={`rules__toc ${turning ? 'btn--disabled' : ''}`} onClick={() => (learning && looking.back ? goOn(learning) : setupLesson())}>
                  <Icon name={looking.back ? 'refresh' : 'play'} size={36} />
                  <Text>{looking.back ? t('回到第 {{n}} 步', { n: looking.back }) : t('从头学')}</Text>
                </View>
                <View className='rules__round' aria-label={t('章节目录')} onClick={openContents}>
                  <Icon name='list' size={40} />
                </View>
                {looking.next && (
                  <View className={`btn btn--primary ${turning ? 'btn--disabled' : ''}`} onClick={() => browse((list) => list.find((u) => u.id === looking.next && u.available))}>
                    {t('看下一段')}
                  </View>
                )}
              </View>
            )}
            {choosing && text.trim() && found && (
              <ScrollView className='rules__found' scrollY>
                {found.items.slice(0, 20).map((x) => {
                  const off = !!ruled && !ruled.has(x.id)
                  return (
                    <View key={x.id} className={`rules__hit ${off ? 'rules__hit--off' : ''}`} onClick={() => openTitle(x)}>
                      <Text className='rules__hit-name'>{x.name}</Text>
                      {off && <Text className='rules__hit-note'>{t('暂无规则资料')}</Text>}
                    </View>
                  )
                })}
                {!found.items.length && <Text className='rules__hit-none'>{t('库里没有找到这个名字')}</Text>}
              </ScrollView>
            )}
            {!stepping && !looking && !(choosing && text.trim()) && tips.length > 0 && (
              <ScrollView className='rules__tips' scrollX>
                <View className='rules__tips-row'>
                  {tips.map((x) => (
                    <Text key={x.text} className='chip' onClick={x.go}>
                      {x.text}
                    </Text>
                  ))}
                </View>
              </ScrollView>
            )}
            <View className='rules__line'>
              <Textarea
                className='rules__input'
                value={text}
                autoHeight
                maxlength={info?.question_max_chars ?? 200}
                confirmType='send'
                cursorSpacing={40}
                showConfirmBar={false}
                placeholder={choosing ? t('输入桌游名，从库里选') : !forRules ? t('想玩什么，或有什么想问') : empty ? t('向{{name}}询问规则', { name }) : t('继续提问')}
                placeholderClass='rules__ph'
                onInput={(e) => setText(e.detail.value)}
                // 浏览器在回车事件之后才插入换行；等它写进来再发送，否则输入框清不掉
                onConfirm={(e) => {
                  const v = e.detail.value
                  setTimeout(() => send(v), 0)
                }}
              />
              <View className={`rules__send ${text.trim() && !asking ? 'rules__send--on' : ''}`} aria-label={t('发送')} onClick={() => send(text)}>
                <Icon name='send' size={36} />
              </View>
            </View>
            {(game || (!staff && rulesOn)) && (
              <View className='rules__tools'>
                <View className='rules__game' aria-label={swappable ? t('更换桌游') : undefined} onClick={() => swappable && swap()}>
                  <Icon name='box' size={28} />
                  <Text className='rules__game-name'>{choosing ? t('正在选桌游') : game ? game.name : t('选择桌游')}</Text>
                  {swappable && !choosing && <Icon name='chev' size={24} className='rules__game-go' />}
                </View>
                {choosing && (
                  <View className='rules__cancel' onClick={() => (setChoosing(false), setText(''))}>
                    {t('取消')}
                  </View>
                )}
              </View>
            )}
          </View>
        </>
      )}

      <Sheet open={panel?.kind === 'menu'} onClose={() => setPanel(undefined)} dim>
        <View>
          {!empty && !asking && (
            <View className='rules__menu' onClick={restart}>
              <Icon name='plus' size={40} />
              <Text>{t('新对话')}</Text>
            </View>
          )}
        </View>
      </Sheet>

      <Sheet open={panel?.kind === 'contents'} onClose={() => setPanel(undefined)} dim>
        <View className='rules__sheet-head'>
          <Text className='rules__sheet-title'>{t('章节目录')}</Text>
          <View className='rules__close' aria-label={t('关闭')} onClick={() => setPanel(undefined)}>
            <Icon name='close' size={40} />
          </View>
        </View>
        {units.length ? (
          <LessonContents
            units={units}
            me={learning}
            open={lastTurn && 'lesson' in lastTurn && lastTurn.lesson.kind === 'unit' ? lastTurn.lesson.unit.id : learning?.at}
            onOpen={(u) => browse((list) => list.find((y) => y.id === u.id && y.available))}
          />
        ) : pathFailed ? (
          <Text className='muted' onClick={loadPath}>
            {t('{{error}}，点这里重试', { error: pathFailed })}
          </Text>
        ) : path && path.id === game?.edition_id ? (
          <>
            <Text className='muted'>{t('先选好几个人玩，才能列出适合本桌的章节。')}</Text>
            <View
              className='btn btn--primary'
              onClick={() => {
                setPanel(undefined)
                setupLesson()
                afterSetup.current = 'contents'
              }}
            >
              {t('选择人数')}
            </View>
          </>
        ) : (
          <Text className='muted'>{t('加载中…')}</Text>
        )}
      </Sheet>

      <Sheet open={panel?.kind === 'games'} onClose={() => setPanel(undefined)} dim>
        <Text className='rules__sheet-title'>{t('更换桌游')}</Text>
        <View className='rules__scroll'>{info?.games.map(gameRow)}</View>
      </Sheet>

      <Sheet open={panel?.kind === 'entries'} onClose={() => setPanel(undefined)} dim>
        <View className='rules__sheet-head'>
          <Text className='rules__sheet-title'>{t('规则条目')}</Text>
          <View className='rules__close' aria-label={t('关闭')} onClick={() => setPanel(undefined)}>
            <Icon name='close' size={40} />
          </View>
        </View>
        <ScrollView className='rules__scroll' scrollY scrollIntoView={basis}>
          {!shown && <Text className='muted'>{t('加载中…')}</Text>}
          {shown?.map((e, at) => {
            const note = (n: RuleEntry['notes'][number]) => (
              <View key={n.basis + n.text} className={`rules__note ${n.marked ? 'rules__note--on' : ''}`}>
                <Text className='rules__note-kind'>{`${noteLabel(n.kind, t)} · ${n.basis}`}</Text>
                <Text userSelect>{n.text}</Text>
              </View>
            )
            return (
              <View key={at} className='rules__entry'>
                <View className='rules__entry-head'>
                  <Text className='rules__entry-from'>{[e.label, originText(e.origin)].filter(Boolean).join(' · ')}</Text>
                  {e.original && <Text className='tag tag--gray'>{originalText(e.original)}</Text>}
                </View>
                {e.title && <Text className='rules__entry-title'>{e.title}</Text>}
                {e.notes.filter((n) => n.kind === 'ERRATA').map(note)}
                <Text className='rules__entry-text' userSelect>
                  {e.segments.map((s, k) => (
                    <Text key={k} id={at === firstMarked && k === e.segments.findIndex((x) => x.marked) ? 'rules-basis' : undefined} className={s.marked ? 'rules__mark' : ''}>
                      {s.text}
                    </Text>
                  ))}
                </Text>
                {e.notes.filter((n) => n.kind !== 'ERRATA').map(note)}
              </View>
            )
          })}
        </ScrollView>
      </Sheet>

      <Sheet open={!!marked} onClose={() => setPanel(undefined)} dim>
        {marked && (
          <>
            <View>
              <Text className='rules__sheet-title'>{t('反馈已记录')}</Text>
              <Text className='rules__sheet-lead'>{t('可补充原因，便于核对。')}</Text>
            </View>
            <View className='rules__reasons'>
              {REASONS.map(([code, label]) => (
                <View key={code} className={`rules__reason ${marked.feedback_reason === code ? 'rules__reason--on' : ''}`} onClick={() => rate(marked, false, code)}>
                  <Text>{t(label)}</Text>
                  {marked.feedback_reason === code && <Icon name='check' size={36} />}
                </View>
              ))}
            </View>
            <View className='rules__sheet-ops'>
              {!staff && (
                <View className={`btn btn--ghost ${called[marked.id] ? 'btn--disabled' : ''}`} onClick={() => callStaff(marked, 'RULES')}>
                  {called[marked.id] ? t('已通知店员') : t('请店员协助')}
                </View>
              )}
              <View className='btn btn--primary' onClick={() => setPanel(undefined)}>
                {t('完成')}
              </View>
            </View>
          </>
        )}
      </Sheet>
    </View>
  )
}
