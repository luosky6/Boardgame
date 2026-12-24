/**
 * 店长工作台（S27d，AGT-08；定稿 .ui-final/s27d/final.html）：独立整页，不套后台框架。
 * 左：浅色会话栏；中：对话（步骤、流式回答、结果、卡片）；右：可开关的面板（结果 / 待办 / 任务与文件）。
 * 面板收起时内容直接显示在对话里，打开时对话里只留一行条目。一轮在后台跑，关掉页面也会继续。
 */
import { wbTone } from '../../dicts'
import { dictLabel } from '@boardgame/labels'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Navigate } from 'react-router'
import { Loading, MessagePlugin } from 'tdesign-react'
import { api, ApiError, errorText, unwrap, type Schemas } from '../../api'
import { N_, useT } from '../../i18n'
import { useSession } from '../../session'
import { cardOf, groupTurns, mergeEntries, microYuan, sessionGroup, type Entry, type LiveEvent } from './model'
import { Answer, CARD_TITLE, CardView, Chip, Icon, LinkView, ResultView, Steps, type CardState } from './Parts'
import type { CardInput } from './run'
import type { SourceResults } from './sources'
import { executeCard, followTurn, openFile, uploadFile } from './run'
import './workbench.css'

type Session = Schemas['WbSessionOut']
type Job = Schemas['WbJobOut']
type Tab = 'results' | 'todo' | 'jobs'

const PANEL_KEY = 'agt.wb.panel'
const WINDOW_KEY = 'agt.wb.window'

/** 本标签页的编号：刷新后不变（sessionStorage），另开标签页是新的；后端据此判断"另一个窗口" */
function windowKey(): string {
  const have = sessionStorage.getItem(WINDOW_KEY)
  if (have) return have
  const id = crypto.randomUUID()
  sessionStorage.setItem(WINDOW_KEY, id)
  return id
}
const LAST_KEY = 'agt.wb.last'

interface Live {
  turnId: string
  delta: string
  tool: string | null
  started: number
  stopping: boolean
}

export function Workbench() {
  const { t } = useT()
  const { token, session: me, loading, error, can } = useSession()
  if (!token || error) return <Navigate to='/login' replace />
  if (loading || !me) return <Loading fullscreen />
  if (!can('agt.workbench'))
    return (
      <div className='wb-denied'>
        {t('没有使用助手工作台的权限')}
        <a href='/admin/'>{t('返回后台')}</a>
      </div>
    )
  return <Bench who={me.staff?.display_name ?? ''} role={me.staff?.role_name ?? ''} />
}

function Bench({ who, role }: { who: string; role: string }) {
  const { t } = useT()
  const qc = useQueryClient()
  const windowId = useMemo(windowKey, [])
  const [q, setQ] = useState('')
  const [active, setActive] = useState<string | null>(() => localStorage.getItem(LAST_KEY))
  const [entries, setEntries] = useState<Entry[]>([])
  const [mine, setMine] = useState(true)
  const [live, setLive] = useState<Live | null>(null)
  const [panel, setPanel] = useState(() => localStorage.getItem(PANEL_KEY) === '1')
  const [tab, setTab] = useState<Tab>('results')
  const [picked, setPicked] = useState<number | null>(null)
  const [cardState, setCardState] = useState<Record<string, { state: CardState; error?: string; line?: number; note?: string; results?: SourceResults }>>({})
  const [text, setText] = useState('')
  const [tick, setTick] = useState(0)
  const abort = useRef<AbortController | null>(null)
  const lastSeq = useRef(0)
  const [archived, setArchived] = useState(false)
  const scroller = useRef<HTMLDivElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  const sessions = useQuery({
    queryKey: ['wb-sessions', q, archived],
    queryFn: () => unwrap(api.GET('/api/v1/agt/wb/sessions', { params: { query: { q, archived } } })),
    refetchInterval: 15_000
  })
  const jobs = useQuery({ queryKey: ['wb-jobs'], queryFn: () => unwrap(api.GET('/api/v1/agt/wb/jobs')), refetchInterval: 10_000 })
  const usage = useQuery({ queryKey: ['wb-usage'], queryFn: () => unwrap(api.GET('/api/v1/agt/wb/usage')) })
  const files = useQuery({
    queryKey: ['wb-files', active],
    enabled: !!active,
    queryFn: () => unwrap(api.GET('/api/v1/agt/wb/sessions/{sid}/files', { params: { path: { sid: active! } } }))
  })
  const current = sessions.data?.find((s) => s.id === active)

  useEffect(() => localStorage.setItem(PANEL_KEY, panel ? '1' : '0'), [panel])
  useEffect(() => {
    if (active) localStorage.setItem(LAST_KEY, active)
  }, [active])
  // 没选会话或选的已不存在：选最近的一个
  useEffect(() => {
    if (!sessions.data || q) return
    if (!active || !sessions.data.some((s) => s.id === active)) setActive(sessions.data[0]?.id ?? null)
  }, [sessions.data, active, q])

  // ---------- 读条目、占用窗口 ----------

  const applyEntries = useCallback((more: Entry[]) => {
    if (!more.length) return
    lastSeq.current = Math.max(lastSeq.current, ...more.map((e) => e.seq))
    setEntries((have) => mergeEntries(have, more))
  }, [])

  useEffect(() => {
    abort.current?.abort()
    setEntries([])
    setLive(null)
    setCardState({})
    setPicked(null)
    lastSeq.current = 0
    if (!active) return
    let gone = false
    void unwrap(api.GET('/api/v1/agt/wb/sessions/{sid}/entries', { params: { path: { sid: active }, query: { after: 0 } } }))
      .then((rows) => !gone && applyEntries(rows as Entry[]))
      .catch((e) => MessagePlugin.error(errorText(e)))
    const hold = (force = false) =>
      unwrap(api.POST('/api/v1/agt/wb/sessions/{sid}/hold', { params: { path: { sid: active } }, body: { window: windowId, force } }))
        .then((r) => !gone && setMine(r.mine))
        .catch(() => undefined)
    void hold()
    const timer = setInterval(() => void hold(), 20_000)
    return () => {
      gone = true
      clearInterval(timer)
      void api.POST('/api/v1/agt/wb/sessions/{sid}/release', { params: { path: { sid: active } }, body: { window: windowId, force: false } })
    }
  }, [active, windowId, applyEntries])

  // 打开时正在跑的一轮：接上实时事件
  const running = current?.running_turn_id ?? null
  useEffect(() => {
    if (running && !live) follow(running)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running])

  // 跑的时候每秒刷新"已用 N 秒"
  useEffect(() => {
    if (!live) return
    const id = setInterval(() => setTick((n) => n + 1), 1000)
    return () => clearInterval(id)
  }, [live])

  useEffect(() => {
    const el = scroller.current
    if (el) el.scrollTop = el.scrollHeight
  }, [entries.length, live?.delta, panel])

  function follow(turnId: string) {
    abort.current?.abort()
    const ctl = new AbortController()
    abort.current = ctl
    setLive({ turnId, delta: '', tool: null, started: Date.now(), stopping: false })
    const onEvent = (e: LiveEvent) => {
      if (e.type === 'entry') {
        applyEntries([e.entry])
        if (e.entry.kind === 'ANSWER') setLive((l) => l && { ...l, delta: '' })
        if (e.entry.kind === 'STEP') setLive((l) => l && { ...l, tool: null })
      } else if (e.type === 'delta') setLive((l) => l && { ...l, delta: l.delta + e.text })
      else if (e.type === 'step') setLive((l) => l && { ...l, tool: e.tool })
      else if (e.type === 'stopping') setLive((l) => l && { ...l, stopping: true })
    }
    void followTurn(turnId, () => lastSeq.current, onEvent, ctl.signal)
      .catch((e) => MessagePlugin.error(errorText(e)))
      .finally(() => {
        if (abort.current !== ctl) return
        setLive(null)
        void qc.invalidateQueries({ queryKey: ['wb-sessions'] })
        void qc.invalidateQueries({ queryKey: ['wb-usage'] })
        void qc.invalidateQueries({ queryKey: ['wb-jobs'] })
      })
  }

  // ---------- 操作 ----------

  /** 新建并选中。先放进列表再选中：列表里没有的会话会被当成"已不存在"而切走，并释放占用 */
  async function createSession(): Promise<string> {
    const s = await unwrap(api.POST('/api/v1/agt/wb/sessions', { body: {} }))
    await qc.cancelQueries({ queryKey: ['wb-sessions'] })
    qc.setQueryData<(typeof s)[]>(['wb-sessions', '', false], (have) => [s, ...(have ?? []).filter((x) => x.id !== s.id)])
    setQ('')
    setArchived(false)
    setActive(s.id)
    return s.id
  }

  async function newSession() {
    try {
      await createSession()
    } catch (e) {
      MessagePlugin.error(errorText(e))
    }
  }

  async function send() {
    const body = text.trim()
    if (!body || live) return
    let sid = active
    try {
      if (!sid) {
        sid = await createSession()
        await unwrap(api.POST('/api/v1/agt/wb/sessions/{sid}/hold', { params: { path: { sid } }, body: { window: windowId, force: false } }))
      }
      const r = await unwrap(api.POST('/api/v1/agt/wb/sessions/{sid}/turns', { params: { path: { sid } }, body: { text: body, window: windowId } }))
      setText('')
      follow(r.turn_id)
      void qc.invalidateQueries({ queryKey: ['wb-sessions'] })
    } catch (e) {
      if (e instanceof ApiError && e.code === 'AGT_SESSION_HELD') setMine(false)
      MessagePlugin.error(errorText(e))
    }
  }

  async function stop() {
    if (!live) return
    setLive({ ...live, stopping: true })
    await api.POST('/api/v1/agt/wb/turns/{turn_id}/stop', { params: { path: { turn_id: live.turnId } } })
  }

  async function takeOver() {
    if (!active) return
    const r = await unwrap(api.POST('/api/v1/agt/wb/sessions/{sid}/hold', { params: { path: { sid: active } }, body: { window: windowId, force: true } }))
    setMine(r.mine)
  }

  async function rename(s: Session) {
    const title = window.prompt(t('会话名称'), s.title)?.trim()
    if (!title) return
    await unwrap(api.PATCH('/api/v1/agt/wb/sessions/{sid}', { params: { path: { sid: s.id } }, body: { title } })).catch((e) =>
      MessagePlugin.error(errorText(e))
    )
    void qc.invalidateQueries({ queryKey: ['wb-sessions'] })
  }

  async function archive(s: Session, on: boolean) {
    try {
      await unwrap(api.PATCH('/api/v1/agt/wb/sessions/{sid}', { params: { path: { sid: s.id } }, body: { archived: on } }))
      if (s.id === active) setActive(null)
      void qc.invalidateQueries({ queryKey: ['wb-sessions'] })
    } catch (e) {
      MessagePlugin.error(errorText(e))
    }
  }

  async function remove(s: Session) {
    if (!window.confirm(t('删除会话"{{title}}"？对话和上传的文件都会删除', { title: s.title }))) return
    try {
      await unwrap(api.DELETE('/api/v1/agt/wb/sessions/{sid}', { params: { path: { sid: s.id } } }))
      if (s.id === active) setActive(null)
      void qc.invalidateQueries({ queryKey: ['wb-sessions'] })
    } catch (e) {
      MessagePlugin.error(errorText(e))
    }
  }

  async function confirmCard(cardId: string, input?: CardInput) {
    const before = cardState[cardId]?.results
    setCardState((m) => ({ ...m, [cardId]: { state: 'BUSY', results: before } }))
    try {
      if (input?.build) input = { build: { ...input.build, session_id: active } }
      const { order: done, sources, job } = await executeCard(cardId, input)
      if (sources) {
        const results = { ...before, ...sources }
        const failed = Object.values(results).filter((r) => !r.ok).length
        const saved = Object.values(results).length - failed
        void qc.invalidateQueries({ queryKey: ['rul-sources'] })
        void qc.invalidateQueries({ queryKey: ['wb-sessions'] })
        if (failed) {
          const error = t('已保存 {{n}} 个，{{m}} 个没有保存；可以再试，或改成只登记链接', { n: saved, m: failed })
          setCardState((m) => ({ ...m, [cardId]: { state: 'FAILED', results, error } }))
          return
        }
        const note = t('已保存 {{n}} 个来源，可在"规则配置 → 桌游助手 → 规则来源"查看', { n: saved })
        setCardState((m) => ({ ...m, [cardId]: { state: 'CONFIRMED', results, note } }))
        MessagePlugin.success(t('已完成'))
        return
      }
      const note = done ? t('已入库 {{n}} 盒：{{codes}}', { n: done.copies.length, codes: done.copies.join('、') }) : job ? t('已在后台开始，进度在右边的"任务与文件"里看') : undefined
      if (job) void qc.invalidateQueries({ queryKey: ['wb-jobs'] })
      setCardState((m) => ({ ...m, [cardId]: { state: 'CONFIRMED', note } }))
      MessagePlugin.success(t('已完成'))
    } catch (e) {
      const code = e instanceof ApiError ? e.code : ''
      const line = e instanceof ApiError && typeof e.details.line === 'number' ? e.details.line : undefined
      const state: CardState = code === 'AGT_CARD_STALE' ? 'STALE' : code === 'AGT_CARD_EXPIRED' ? 'EXPIRED' : 'FAILED'
      setCardState((m) => ({ ...m, [cardId]: { state, error: state === 'FAILED' ? errorText(e) : undefined, line, results: before } }))
    }
    void qc.invalidateQueries({ queryKey: ['wb-sessions'] })
  }

  async function cancelCard(cardId: string) {
    try {
      await unwrap(api.POST('/api/v1/agt/cards/{card_id}/cancel', { params: { path: { card_id: cardId } } }))
      setCardState((m) => ({ ...m, [cardId]: { state: 'CANCELLED' } }))
      void qc.invalidateQueries({ queryKey: ['wb-sessions'] })
    } catch (e) {
      MessagePlugin.error(errorText(e))
    }
  }

  async function upload(list: FileList | null) {
    if (!list?.length) return
    let sid = active
    if (!sid) {
      try {
        sid = await createSession()
      } catch (e) {
        MessagePlugin.error(errorText(e))
        return
      }
    }
    for (const f of Array.from(list)) {
      try {
        await uploadFile(sid, f)
        MessagePlugin.success(t('已上传 {{name}}', { name: f.name }))
      } catch (e) {
        MessagePlugin.error(errorText(e))
      }
    }
    void qc.invalidateQueries({ queryKey: ['wb-files', sid] })
  }

  async function jobAction(j: Job, action: 'retry' | 'cancel' | 'seen') {
    const path = { params: { path: { jid: j.id } } }
    try {
      if (action === 'retry') await unwrap(api.POST('/api/v1/agt/wb/jobs/{jid}/retry', path))
      else if (action === 'cancel') await unwrap(api.POST('/api/v1/agt/wb/jobs/{jid}/cancel', path))
      else await unwrap(api.POST('/api/v1/agt/wb/jobs/{jid}/seen', path))
    } catch (e) {
      MessagePlugin.error(errorText(e))
    }
    void qc.invalidateQueries({ queryKey: ['wb-jobs'] })
  }

  // ---------- 派生数据 ----------

  const stateOf = (e: Entry): CardState => {
    const id = String(((e.data.card as { data?: { card_id?: string } }) ?? {}).data?.card_id ?? '')
    const local = cardState[id]?.state
    if (local) return local
    const st = String(e.data.status ?? 'PROPOSED')
    // 点过确认但原接口报错的：刷新后也显示失败，不能显示成已完成
    if (st === 'CONFIRMED' && e.data.result && e.data.result !== 'OK') return 'FAILED'
    if (st === 'PROPOSED' && typeof e.data.expires === 'string' && new Date(e.data.expires).getTime() < Date.now())
      return 'EXPIRED'
    return (['CONFIRMED', 'CANCELLED', 'EXPIRED'].includes(st) ? st : 'PROPOSED') as CardState
  }
  const results = entries.filter((e) => e.kind === 'RESULT')
  const cards = entries.filter((e) => e.kind === 'CARD')
  const pendingCards = cards.filter((e) => stateOf(e) === 'PROPOSED')
  const jobList = jobs.data ?? []
  const runningJobs = jobList.filter((j) => j.status === 'QUEUED' || j.status === 'RUNNING')
  const unseenJobs = jobList.filter((j) => (j.status === 'DONE' || j.status === 'FAILED') && !j.seen)
  const resultNo = new Map(results.map((e, i) => [e.seq, i + 1]))
  const pickedResult = results.find((e) => e.seq === picked) ?? results[results.length - 1]
  const lastTurnCost = usage.data?.last_turn_micro
  const elapsed = live ? Math.round((Date.now() - live.started) / 1000) : 0
  void tick

  const openInPanel = (t2: Tab, seq?: number) => {
    setPanel(true)
    setTab(t2)
    if (seq !== undefined) setPicked(seq)
  }

  const groups = useMemo(() => {
    const now = new Date()
    const out: Record<'today' | 'week' | 'older', Session[]> = { today: [], week: [], older: [] }
    for (const s of sessions.data ?? []) out[sessionGroup(s.last_used_at, now)].push(s)
    return out
  }, [sessions.data])

  // ---------- 渲染 ----------

  const renderEntry = (e: Entry, i: number, turn: Entry[]) => {
    switch (e.kind) {
      case 'ASK':
        return (
          <div key={e.seq} className='wb-q'>
            {String(e.data.text)}
          </div>
        )
      case 'STEP': {
        if (turn[i - 1]?.kind === 'STEP') return null // 连续的步骤合成一组
        const run: Entry[] = []
        for (let j = i; j < turn.length && turn[j].kind === 'STEP'; j++) run.push(turn[j])
        const tail = turn[i + run.length]
        const isLast = !tail && live && turn[0]?.turn_id === live.turnId
        return <Steps key={e.seq} steps={run} running={isLast ? live?.tool : null} />
      }
      case 'ANSWER':
        return <Answer key={e.seq} text={String(e.data.text ?? '')} unverified={e.data.unverified as string[]} />
      case 'RESULT': {
        const rep = String(((e.data.card as { data?: { report?: string } }) ?? {}).data?.report ?? '')
        const no = resultNo.get(e.seq)
        if (panel)
          return (
            <Chip
              key={e.seq}
              icon='chart'
              tone='brand'
              title={
                <>
                  <span className='wb-b'>{t('结果 {{n}}', { n: no })}</span> · {dictLabel('agt.report_kind', rep)}
                </>
              }
              on={pickedResult?.seq === e.seq && tab === 'results'}
              onClick={() => openInPanel('results', e.seq)}
            />
          )
        return (
          <div key={e.seq} className='wb-inline-result'>
            <div className='wb-rbar'>
              <span className='wb-b'>{t('结果 {{n}}', { n: no })}</span>
              <span className='wb-sp' />
              <button className='wb-linkbtn' onClick={() => openInPanel('results', e.seq)}>
                {t('在面板打开')}
              </button>
            </div>
            <ResultView entry={e} />
          </div>
        )
      }
      case 'CARD': {
        const id = String(((e.data.card as { data?: { card_id?: string } }) ?? {}).data?.card_id ?? '')
        const st = stateOf(e)
        if (panel)
          return (
            <Chip
              key={e.seq}
              icon='gear'
              tone='warn'
              title={<span className='wb-b'>{t(CARD_TITLE[cardOf(e)?.action ?? ''] ?? N_('卡片'))}</span>}
              tag={<span className={`wb-tag ${st === 'PROPOSED' ? 'warn' : 'gray'}`}>{st === 'PROPOSED' ? t('待确认') : t('已处理')}</span>}
              onClick={() => openInPanel('todo')}
            />
          )
        return (
          <CardView
            key={e.seq}
            entry={e}
            state={st}
            error={cardState[id]?.error}
            readOnly={!mine}
            errorLine={cardState[id]?.line}
            note={cardState[id]?.note}
            results={cardState[id]?.results}
            onConfirm={(input) => void confirmCard(id, input)}
            onCancel={() => void cancelCard(id)}
          />
        )
      }
      case 'LINK':
        return <LinkView key={e.seq} entry={e} />
      case 'JOB': {
        const jid = String(((e.data.card as { data?: { job_id?: string } }) ?? {}).data?.job_id ?? '')
        const j = jobList.find((x) => x.id === jid)
        return (
          <Chip
            key={e.seq}
            icon='clock'
            tone='brand'
            title={
              <>
                <span className='wb-b'>{t('后台任务')}</span> · {j?.title ?? ''}
              </>
            }
            tag={j && <JobTag j={j} />}
            onClick={() => openInPanel('jobs')}
          />
        )
      }
      case 'NOTE':
        return (
          <div key={e.seq} className='wb-note'>
            {String(e.data.text ?? '')}
          </div>
        )
      default:
        return null
    }
  }

  return (
    <div className='wb'>
      <header className='wb-top'>
        <div className='wb-logo'>
          <Icon name='spark' size={18} />
        </div>
        <span className='wb-title'>{t('助手工作台')}</span>
        <span className='wb-sp' />
        <a href='/admin/' className='wb-back'>
          <Icon name='back' size={16} />
          {t('返回后台')}
        </a>
        <div className='wb-avatar' title={role}>
          {(who || role).slice(0, 2)}
        </div>
      </header>
      <div className='wb-body'>
        <aside className='wb-sessions'>
          <div className='wb-shd'>
            <button className='wb-newbtn' onClick={() => void newSession()}>
              <Icon name='plus' size={16} />
              {t('新建会话')}
            </button>
            <label className='wb-search'>
              <Icon name='search' size={15} />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('搜索会话标题')} />
            </label>
          </div>
          <div className='wb-slist'>
            {(['today', 'week', 'older'] as const).map(
              (g) =>
                groups[g].length > 0 && (
                  <div key={g}>
                    <div className='wb-grp'>{t(GROUP[g])}</div>
                    {groups[g].map((s) => (
                      <div key={s.id} className={`wb-sess${s.id === active ? ' on' : ''}`} onClick={() => setActive(s.id)}>
                        <span className='n'>
                          {(s.pending_cards > 0 || s.running_turn_id) && <span className={`wb-dot${s.pending_cards ? ' warn' : ''}`} />}
                          <span className='wb-ellipsis'>{s.title}</span>
                        </span>
                        <span className='m'>
                          {s.running_turn_id ? t('回答中…') : new Date(s.last_used_at).toLocaleString(undefined, { timeZone: 'Asia/Shanghai', hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })}
                          {s.pending_cards > 0 && ` · ${t('{{n}} 张待确认', { n: s.pending_cards })}`}
                        </span>
                        <span className='wb-sact'>
                          <button title={t('改名')} onClick={(ev) => (ev.stopPropagation(), void rename(s))}>
                            {t('改名')}
                          </button>
                          <button onClick={(ev) => (ev.stopPropagation(), void archive(s, !archived))}>
                            {archived ? t('取消归档') : t('归档')}
                          </button>
                          <button title={t('删除')} onClick={(ev) => (ev.stopPropagation(), void remove(s))}>
                            {t('删除')}
                          </button>
                        </span>
                      </div>
                    ))}
                  </div>
                )
            )}
            {sessions.data?.length === 0 && (
              <div className='wb-empty'>{q ? t('没有找到') : archived ? t('没有归档的会话') : t('还没有会话，直接在右边提问即可')}</div>
            )}
            <button className='wb-linkbtn wb-archived' onClick={() => setArchived((v) => !v)}>
              {archived ? t('返回会话列表') : t('查看已归档')}
            </button>
          </div>
          <button className='wb-sft' onClick={() => openInPanel('jobs')}>
            <Icon name='clock' size={14} />
            {unseenJobs.length
              ? t('{{n}} 个后台任务已结束，点这里查看', { n: unseenJobs.length })
              : runningJobs.length
                ? t('后台任务 {{n}} 个进行中', { n: runningJobs.length })
                : t('后台任务')}
          </button>
        </aside>

        <main className='wb-chat'>
          <div className='wb-chathd'>
            <span className='wb-ct'>{current?.title ?? t('新会话')}</span>
            <span className='wb-sp' />
            <button className={`wb-pbtn${panel ? ' on' : ''}`} onClick={() => setPanel(!panel)}>
              <Icon name='panel' size={16} />
              {t('面板')}
              {pendingCards.length > 0 && <span className='wb-badge'>{pendingCards.length}</span>}
            </button>
          </div>
          {!mine && (
            <div className='wb-banner warn'>
              {t('这个会话正在另一个窗口使用，这里只读。')}
              <button className='wb-linkbtn' onClick={() => void takeOver()}>
                {t('在这里继续')}
              </button>
            </div>
          )}
          <div className='wb-scroll' ref={scroller}>
            <div className={`wb-col${panel ? '' : ' wide'}`}>
              {entries.length === 0 && !live && (
                <div className='wb-hello'>
                  <div className='wb-b'>{t('可以问经营情况、让助手改设置、处理待办')}</div>
                  <div className='wb-muted wb-sm'>{t('例如："这周生意怎么样，和上周比"、"把基础查询的推荐数改成 5"、"做一份上个月的经营小结"')}</div>
                </div>
              )}
              {groupTurns(entries).map((g) => g.entries.map((e, i) => renderEntry(e, i, g.entries)))}
              {live && live.tool && !entries.some((e) => e.turn_id === live.turnId && e.kind === 'STEP') && <Steps steps={[]} running={live.tool} />}
              {live && live.delta && <Answer text={live.delta} streaming />}
              {live && !live.delta && !live.tool && <div className='wb-thinking'>{live.stopping ? t('正在停止…') : t('思考中…')}</div>}
            </div>
          </div>
          <div className='wb-composer'>
            <div className={`wb-box${panel ? '' : ' wide'}`}>
              <textarea
                value={text}
                disabled={!mine}
                placeholder={t('继续问，或者让助手改设置、处理待办…（Shift + Enter 换行）')}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault()
                    void send()
                  }
                }}
              />
              <div className='wb-bar'>
                <button className='wb-iconbtn' title={t('上传文件')} disabled={!mine} onClick={() => fileInput.current?.click()}>
                  <Icon name='clip' size={18} />
                </button>
                <input ref={fileInput} type='file' hidden multiple accept='.jpg,.jpeg,.png,.webp,.pdf,.xlsx,.xls,.csv' onChange={(e) => void upload(e.target.files).then(() => (e.target.value = ''))} />
                {live && <span className='wb-cost'>{t('已用 {{s}} 秒', { s: elapsed })}</span>}
                <span className='wb-sp' />
                <span className='wb-cost'>
                  {lastTurnCost != null && t('上一轮 {{a}} · ', { a: microYuan(lastTurnCost) })}
                  {t('今天 {{a}}', { a: microYuan(usage.data?.today_micro ?? 0) })}
                </span>
                {live ? (
                  <button className='wb-stop' onClick={() => void stop()} disabled={live.stopping}>
                    <Icon name='stop' size={14} />
                    {t('停止')}
                  </button>
                ) : (
                  <button className='wb-send' onClick={() => void send()} disabled={!text.trim() || !mine}>
                    <Icon name='send' size={18} />
                  </button>
                )}
              </div>
            </div>
            <div className='wb-hint'>{t('回答由 AI 生成，数字以后台报表为准；改数据都要你点确认')}</div>
          </div>
        </main>

        {panel && (
          <section className='wb-panel'>
            <div className='wb-ph'>
              <div className='wb-tabs'>
                <span className={tab === 'results' ? 'on' : ''} onClick={() => setTab('results')}>
                  <Icon name='chart' size={15} />
                  {t('结果')}
                </span>
                <span className={tab === 'todo' ? 'on' : ''} onClick={() => setTab('todo')}>
                  <Icon name='card' size={15} />
                  {t('待办')}
                  {pendingCards.length > 0 && <span className='wb-badge'>{pendingCards.length}</span>}
                </span>
                <span className={tab === 'jobs' ? 'on' : ''} onClick={() => setTab('jobs')}>
                  <Icon name='clock' size={15} />
                  {t('任务与文件')}
                  {unseenJobs.length > 0 && <span className='wb-badge'>{unseenJobs.length}</span>}
                </span>
              </div>
              <button className='wb-iconbtn' title={t('收起面板')} onClick={() => setPanel(false)}>
                <Icon name='x' size={16} />
              </button>
            </div>
            <div className='wb-pb'>
              {tab === 'results' &&
                (results.length ? (
                  <>
                    <div className='wb-restab'>
                      {results.map((e) => {
                        const rep = String(((e.data.card as { data?: { report?: string } }) ?? {}).data?.report ?? '')
                        return (
                          <span key={e.seq} className={pickedResult?.seq === e.seq ? 'on' : ''} onClick={() => setPicked(e.seq)}>
                            {t('结果 {{n}}', { n: resultNo.get(e.seq) })} · {dictLabel('agt.report_kind', rep)}
                          </span>
                        )
                      })}
                    </div>
                    {pickedResult && <ResultView entry={pickedResult} />}
                  </>
                ) : (
                  <div className='wb-empty'>{t('本会话还没有分析结果')}</div>
                ))}
              {tab === 'todo' &&
                (cards.length ? (
                  [...pendingCards, ...cards.filter((e) => stateOf(e) !== 'PROPOSED')].map((e) => {
                    const id = String(((e.data.card as { data?: { card_id?: string } }) ?? {}).data?.card_id ?? '')
                    return (
                      <CardView
                        key={e.seq}
                        entry={e}
                        state={stateOf(e)}
                        error={cardState[id]?.error}
                        readOnly={!mine}
                        errorLine={cardState[id]?.line}
            note={cardState[id]?.note}
            results={cardState[id]?.results}
            onConfirm={(input) => void confirmCard(id, input)}
                        onCancel={() => void cancelCard(id)}
                      />
                    )
                  })
                ) : (
                  <div className='wb-empty'>{t('本会话没有待确认的卡片')}</div>
                ))}
              {tab === 'jobs' && (
                <>
                  <div className='wb-sm wb-b'>{t('后台任务')}</div>
                  {jobList.length === 0 && <div className='wb-empty'>{t('还没有后台任务；可以让助手"做一份上个月的经营小结"')}</div>}
                  {jobList.map((j) => (
                    <JobCard key={j.id} j={j} onAction={(a) => void jobAction(j, a)} />
                  ))}
                  <div className='wb-sm wb-b wb-gap'>
                    {t('文件')}
                    <span className='wb-xs wb-ph'>{t('单个 ≤ 50 MB，保留 180 天')}</span>
                  </div>
                  {(files.data ?? []).map((f) => (
                    <div key={f.id} className='wb-file'>
                      <span className='wb-ficon'>{f.name.split('.').pop()?.toUpperCase()}</span>
                      <div className='wb-grow'>
                        <button className='wb-linkbtn' onClick={() => void openFile(f.id, f.name).catch((e) => MessagePlugin.error(errorText(e)))}>
                          {f.name}
                        </button>
                        <div className='wb-xs wb-ph'>{f.size >= 1048576 ? `${(f.size / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(f.size / 1024))} KB`}</div>
                      </div>
                      <button
                        className='wb-iconbtn'
                        title={t('删除')}
                        onClick={() =>
                          void unwrap(api.DELETE('/api/v1/agt/wb/files/{fid}', { params: { path: { fid: f.id } } }))
                            .then(() => qc.invalidateQueries({ queryKey: ['wb-files', active] }))
                            .catch((e) => MessagePlugin.error(errorText(e)))
                        }
                      >
                        <Icon name='x' size={14} />
                      </button>
                    </div>
                  ))}
                  <button className='wb-btn wb-self' disabled={!mine} onClick={() => fileInput.current?.click()}>
                    <Icon name='clip' size={14} />
                    {t('上传文件')}
                  </button>
                </>
              )}
            </div>
          </section>
        )}
      </div>
    </div>
  )
}

function JobTag({ j }: { j: Job }) {
  const { t } = useT()
  // 停下来等店长选规则书，不是真的失败（S29）
  if (j.status === 'FAILED' && j.error === 'PICK_BOOK') return <span className='wb-tag warn'>{t('等您选择')}</span>
  return <span className={`wb-tag ${wbTone('agt.job_status', j.status)}`}>{dictLabel('agt.job_status', j.status)}</span>
}

const JOB_ERROR: Record<string, string> = {
  TIMEOUT: N_('超过时间上限'),
  RESTARTED: N_('服务重启了 3 次都没跑完'),
  ERROR: N_('出错了'),
  // 规则书建库（S24c）
  BUDGET: N_('这次建库的费用到了上限；可以在"规则配置 → 桌游助手"调高后重试，做过的步骤不会重复付费'),
  MODEL: N_('模型没有给出可用的结果，可以重试，做过的步骤不会重复付费'),
  OCR: N_('文字识别失败，可以重试，做过的步骤不会重复付费'),
  NO_TEXT: N_('规则书里没有读到文字'),
  BOOK_TOO_LONG: N_('规则书太长，超过了一次能处理的长度，不能建库；可以去掉不需要的资料再试'),
  PICK_BOOK: N_('同时选了中文和外文规则书，要先选定用哪一份'),
  SOURCE_GONE: N_('规则书文件已经删除，请重新生成卡片'),
  FEW_TESTS: N_('测试题没有出够，可能规则书内容太少；可以重试'),
  LESSON_CHANGED: N_('发起之后店长又确认过讲解，草稿没有写入；要换成新草稿请重新发起'),
  NO_LESSON: N_('没有起草出可用的讲解，可以重试'),
  KB_GONE: N_('草稿或桌游版本已经删除'),
  CHANGED: N_('测试期间草稿改过，请重新测试'),
  PDF_PASSWORD: N_('这份 PDF 有打开密码，不能建库'),
  PDF_BROKEN: N_('这份 PDF 打不开'),
  PDF_TOO_LONG: N_('页数太多，不能建库')
}

const GROUP = { today: N_('今天'), week: N_('最近 7 天'), older: N_('更早') }

/** 建库、重新测试的结果（S24c）：数量和下一步，内容到规则库里核对 */
function KbResult({ r }: { r: Record<string, unknown> }) {
  const { t } = useT()
  const n = (k: string) => Number(r[k] ?? 0)
  const pages = (k: string) => (Array.isArray(r[k]) ? (r[k] as string[]) : [])
  const c = (r.counts ?? {}) as Record<string, Record<string, number>>
  const of = (g: string) => ['PITFALL', 'NORMAL', 'NONE'].reduce((s, k) => s + (c[k]?.[g] ?? 0), 0)
  const cost = <span className='wb-xs wb-muted'>{t('费用约 {{yuan}} 元', { yuan: (n('cost_micro') / 1_000_000).toFixed(4) })}</span>
  // 单独起草讲解、学完测试（S24b、S31）
  const quiz = (r.quiz ?? {}) as Record<string, number>
  if (!('tests' in r))
    return (
      <div className='wb-po'>
        {'lesson' in r && <span className='wb-sm'>{t('讲解起草了 {{n}} 个单元', { n: n('lesson') })}</span>}
        {'quiz_stop' in r ? (
          <span className='wb-sm'>{t('学完测试没有做完，可以在讲解页签单独再测')}</span>
        ) : (
          <span className='wb-sm'>{t('学完测试：答对 {{a}}，漏讲 {{b}}，讲错或讲不清 {{c}}', { a: quiz.RIGHT ?? 0, b: quiz.MISS ?? 0, c: quiz.WRONG ?? 0 })}</span>
        )}
        {cost}
        <span className='wb-sm'>{t('下一步：到"规则配置 → 桌游助手 → 规则库"的讲解页签逐个确认')}</span>
      </div>
    )
  return (
    <div className='wb-po'>
      <span className='wb-sm'>
        {'terms' in r
          ? t('规则书 {{a}} 段，易错点和说明 {{b}} 条，其中 {{c}} 条要店长确认；译名和叫法 {{d}} 条', { a: n('sections'), b: n('patches'), c: n('pending'), d: n('terms') })
          : t('小节 {{a}} 个，补丁卡 {{b}} 张，其中 {{c}} 张要店长确认', { a: n('sections'), b: n('patches'), c: n('pending') })}
      </span>
      <span className='wb-sm'>
        {t('测试题 {{n}} 道：答对 {{a}}，没答对 {{b}}，答错或编造 {{c}}，出错 {{d}}', { n: n('tests'), a: of('RIGHT'), b: of('MISS'), c: of('WRONG'), d: of('BROKEN') })}
      </span>
      <span className={`wb-sm ${r.passed ? '' : 'down'}`}>{r.passed ? t('模型初判达到发布标准，还要店长复核') : t('模型初判没有达到发布标准')}</span>
      {pages('ocr_pages').length > 0 && <span className='wb-xs wb-muted'>{t('做过文字识别的页，请重点核对：{{list}}', { list: pages('ocr_pages').join('、') })}</span>}
      {pages('cut_pages').length > 0 && <span className='wb-xs down'>{t('这些页文字太多，识别不完整：{{list}}', { list: pages('cut_pages').join('、') })}</span>}
      {n('figures') > 0 && <span className='wb-sm'>{t('有 {{n}} 处图表要在规则库里核对，没核对完不能发布', { n: n('figures') })}</span>}
      {n('lesson') > 0 && <span className='wb-sm'>{t('讲解起草了 {{n}} 个单元', { n: n('lesson') })}</span>}
      {cost}
      <span className='wb-sm'>{t('下一步：到"规则配置 → 桌游助手 → 规则库"核对、复核测试，再发布')}</span>
    </div>
  )
}

/** 同时选了中文和外文规则书：列出规则上的差别，店长选定后接着建库（S29） */
function PickBook({ id }: { id: string }) {
  const { t } = useT()
  const qc = useQueryClient()
  const path = { params: { path: { jid: id } } }
  const { data, isError } = useQuery({ queryKey: ['wb-book', id], queryFn: () => unwrap(api.GET('/api/v1/agt/wb/jobs/{jid}/rule-book', path)) })
  const [busy, setBusy] = useState(false)
  async function pick(book: 'ZH' | 'OTHER') {
    setBusy(true)
    try {
      await unwrap(api.POST('/api/v1/agt/wb/jobs/{jid}/rule-book', { ...path, body: { book } }))
    } catch (e) {
      MessagePlugin.error(errorText(e))
    }
    setBusy(false)
    void qc.invalidateQueries({ queryKey: ['wb-jobs'] })
  }
  if (isError) return <span className='wb-sm down'>{t('差别没有读出来，请刷新页面再试')}</span>
  if (!data) return null
  const side = (name: string, text: string, at: string) => (
    <span className='wb-xs'>
      <b>{name}</b> {text}
      {at && <span className='wb-muted'>（{at}）</span>}
    </span>
  )
  return (
    <div className='wb-po'>
      <span className='wb-sm'>{t('同时选了中文和外文规则书，请选定用哪一份当正文；另一份只用来收集译名。')}</span>
      <span className='wb-xs wb-muted'>{t('中文：{{list}}', { list: data.zh.join('、') })}</span>
      <span className='wb-xs wb-muted'>{t('外文：{{list}}', { list: data.other.join('、') })}</span>
      {data.diffs.length === 0 && <span className='wb-sm'>{t('没有找到规则上的差别')}</span>}
      {data.diffs.length > 0 && <span className='wb-sm'>{t('AI 找到 {{n}} 处差别，请对照规则书：', { n: data.diffs.length })}</span>}
      {data.diffs.map((x, i) => (
        <div key={i} className='wb-pline'>
          <span className='wb-sm'>{x.topic}</span>
          {side(t('中文版'), x.zh, x.zh_at)}
          {side(t('外文版'), x.other, x.other_at)}
        </div>
      ))}
      <div className='wb-pft'>
        <button className='wb-btn' disabled={busy} onClick={() => void pick('OTHER')}>
          {t('用外文版')}
        </button>
        <button className='wb-btn' disabled={busy} onClick={() => void pick('ZH')}>
          {t('用中文版')}
        </button>
      </div>
    </div>
  )
}

function JobCard({ j, onAction }: { j: Job; onAction: (a: 'retry' | 'cancel' | 'seen') => void }) {
  const { t } = useT()
  const [open, setOpen] = useState(false)
  const r = j.result as Record<string, unknown> | null
  return (
    <div className='wb-kpi wb-job'>
      <div className='wb-row'>
        <span>{j.title}</span>
        <span className='wb-sp' />
        <JobTag j={j} />
      </div>
      {(j.status === 'RUNNING' || j.status === 'QUEUED') && (
        <>
          <div className='wb-prog'>
            <i style={{ width: `${j.progress}%` }} />
          </div>
          <span className='wb-xs wb-muted'>
            {j.step_text ?? t('等待开始')} · {t('关掉页面也会继续')}
          </span>
          <button className='wb-linkbtn wb-self' onClick={() => onAction('cancel')}>
            {t('取消任务')}
          </button>
        </>
      )}
      {j.status === 'FAILED' && j.error === 'PICK_BOOK' && <PickBook id={j.id} />}
      {j.status === 'FAILED' && j.error !== 'PICK_BOOK' && (
        <>
          <span className='wb-sm down'>{t('失败原因：{{why}}', { why: t(JOB_ERROR[j.error ?? ''] ?? j.error ?? '') })}</span>
          <button className='wb-btn wb-self' onClick={() => onAction('retry')}>
            {t('重试')}
          </button>
        </>
      )}
      {j.status === 'DONE' && r && (
        <>
          <button
            className='wb-linkbtn wb-self'
            onClick={() => {
              setOpen(!open)
              if (!j.seen) onAction('seen')
            }}
          >
            {open ? t('收起结果') : t('打开结果')}
          </button>
          {open && (
            <div className='wb-jobres'>
              <div className='wb-xs wb-muted'>{String(r.range ?? '')}</div>
              {'kb_id' in r && <KbResult r={r} />}
              {'overview' in r && <ResultView report='OVERVIEW' numbers={r.overview as Record<string, unknown>} />}
              {'channels' in r && <ResultView report='CHANNELS' numbers={r.channels as Record<string, unknown>} />}
              {'ops' in r && <ResultView report='OPS' numbers={r.ops as Record<string, unknown>} />}
              {'purchase' in r && <ResultView report='PURCHASE' numbers={r.purchase as Record<string, unknown>} />}
            </div>
          )}
        </>
      )}
    </div>
  )
}
