/** M-06 规则库（S24c，RUL-06）：核对建库出来的草稿、复核测试、发布，处理"答得不对"的反馈 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Drawer, MessagePlugin, Popconfirm, Space, Table, Tabs, Typography } from 'tdesign-react'
import { dictLabel } from '@boardgame/labels'
import { api, errorText, unwrap, type Schemas } from '../../api'
import { Detail, DetailHead, Empty, Pill, Section } from '../../components/Detail'
import { DictPill, DictTag } from '../../dicts'
import { N_, useT } from '../../i18n'
import { fmtTime, useWrite } from '../common'
import { byPage, extraTitle, firstTab, isWhole, sectionName, splitBooks, splitNotes } from './kbView'
import { FigureDialog, LessonDialog, PatchDialog, QuestionsDialog, SectionDialog, SynonymsDialog, TestDialog } from './RuleLibraryForms'

export type Kb = Schemas['KbDetail']
type KbListRow = Schemas['KbRow']
type Test = Schemas['KbTestOut']
type Patch = Schemas['KbPatchOut']
type Feedback = Schemas['FeedbackRow']
type Figure = Kb['figures'][number]
type LessonStep = Schemas['KbLessonOut']
type Grade = NonNullable<Schemas['TestReview']['grade']>

const LIST = ['rul-kbs']
const GRADES: Grade[] = ['RIGHT', 'MISS', 'WRONG']

const BLOCKER: Record<string, string> = {
  FIGURES: N_('还有图表没有核对'),
  NOT_TESTED: N_('内容、模型或提示词变过，要重新测试'),
  BROKEN: N_('有测试题没有测出结果，要重新测试'),
  REVIEW: N_('还有必须复核的测试题没有看'),
  NOT_PASSED: N_('没有达到发布标准：易错点题和没写到的题不能答错，普通题要答对九成以上')
}
/** 讲稿段落要店长留意的原因；其他值是独立核对写的说明 */
const LESSON_NOTE: Record<string, string> = {
  NUMBER: N_('有数字在依据里找不到'),
  CHANGED: N_('依据的内容改过'),
  UNSURE: N_('独立核对没有明确通过')
}
const REASON: Record<string, string> = {
  MISMATCH: N_('与规则书不符'),
  OFF_POINT: N_('没有回答到问题'),
  UNCLEAR: N_('没有讲清楚')
}
/** 没有给出答案时的原因 */
const NO_ANSWER: Record<string, string> = {
  NOT_IN_RULES: N_('没有找到答案'),
  UNCLEAR: N_('回答"规则没写清楚"'),
  OFF_TOPIC: N_('回答"与规则无关"'),
  TEACH: N_('转为教学'),
  UNSURE: N_('两次核对的结论不一致，只显示依据，请店员确认'),
  ERROR: N_('提问出错')
}

export function RuleLibrary() {
  const { t } = useT()
  const [open, setOpen] = useState<string>()
  const { data: fb = [] } = useQuery({ queryKey: ['rul-feedback'], queryFn: () => unwrap(api.GET('/api/v1/rul/feedback')) })
  return (
    <>
      <Tabs defaultValue='kbs'>
        <Tabs.TabPanel value='kbs' label={t('全部规则库')}>
          <KbList onOpen={setOpen} />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='feedback' label={fb.length ? t('答得不对（{{n}}）', { n: fb.length }) : t('答得不对')}>
          <FeedbackList rows={fb} onOpen={setOpen} />
        </Tabs.TabPanel>
      </Tabs>
      <Drawer className='detail-drawer' visible={!!open} size='860px' header={t('规则库')} footer={false} destroyOnClose onClose={() => setOpen(undefined)}>
        {open && <KbPanel key={open} id={open} onOpen={setOpen} />}
      </Drawer>
    </>
  )
}

function KbList({ onOpen }: { onOpen: (id: string) => void }) {
  const { t } = useT()
  const { data, isPending } = useQuery({ queryKey: LIST, queryFn: () => unwrap(api.GET('/api/v1/rul/kbs')) })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Alert theme='info' message={t('在门店助手工作台上传规则书 PDF，说"用规则书建库"，建好的草稿会出现在这里；核对、复核测试后才能发布。')} />
      <Table
        rowKey='id'
        loading={isPending}
        data={data ?? []}
        columns={[
          {
            colKey: 'name',
            title: t('桌游'),
            cell: ({ row }: { row: KbListRow }) => (
              <Space direction='vertical' size={2}>
                <b>{row.name}</b>
                <Typography.Text theme='secondary'>{[row.language, row.rulebook_version].join(' · ')}</Typography.Text>
              </Space>
            )
          },
          { colKey: 'version_no', title: t('版次'), width: 80, cell: ({ row }: { row: KbListRow }) => t('第 {{n}} 版', { n: row.version_no }) },
          { colKey: 'status', title: t('状态'), width: 110, cell: ({ row }: { row: KbListRow }) => <DictTag type='rul.kb_status' value={row.status} /> },
          { colKey: 'created_at', title: t('时间'), width: 170, cell: ({ row }: { row: KbListRow }) => fmtTime(row.published_at ?? row.created_at) },
          {
            colKey: 'op',
            title: t('操作'),
            width: 90,
            cell: ({ row }: { row: KbListRow }) => (
              <Button variant='text' theme='primary' onClick={() => onOpen(row.id)}>
                {row.status === 'DRAFT' ? t('核对') : t('查看')}
              </Button>
            )
          }
        ]}
      />
    </Space>
  )
}

/** 改草稿：接口返回改完后的整份内容，直接放进缓存 */
export function useKbWrite<A>(id: string, fn: (a: A) => Promise<Kb>, after?: () => void) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: (kb) => {
      qc.setQueryData(['rul-kb', id], kb)
      void qc.invalidateQueries({ queryKey: LIST })
      after?.()
    },
    onError: (e) => {
      MessagePlugin.error(errorText(e))
    }
  })
}

const pathOf = (id: string) => ({ params: { path: { kb_id: id } } })

function KbPanel({ id, onOpen }: { id: string; onOpen: (id: string | undefined) => void }) {
  const { t } = useT()
  const qc = useQueryClient()
  const { data: kb } = useQuery({ queryKey: ['rul-kb', id], queryFn: () => unwrap(api.GET('/api/v1/rul/kbs/{kb_id}', pathOf(id))) })
  const draft = kb?.status === 'DRAFT'
  const testing = useKbJob(id, draft, 'rule-tests')
  const undone = kb?.figures.filter((x) => !x.status).length ?? 0
  const publish = useKbWrite(
    id,
    () => unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/publish', pathOf(id))),
    () => MessagePlugin.success(t('已发布'))
  )
  const copy = useWrite(() => unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/copy', { ...pathOf(id), headers: { 'Idempotency-Key': crypto.randomUUID() } })), [LIST], t('已复制成草稿'))
  const drop = useWrite(() => unwrap(api.DELETE('/api/v1/rul/kbs/{kb_id}', pathOf(id))), [LIST], t('已删除'))
  if (!kb) return null
  const pending = kb.patches.filter((p) => p.status === 'PENDING').length
  const whole = isWhole(kb)
  const { pitfalls, notes, pitfallsWaiting, notesWaiting } = splitNotes(kb)
  const { book, official } = splitBooks(kb)
  const count = (label: string, n: number) => (n ? `${label}（${n}）` : label)
  return (
    <Detail>
      <DetailHead
        title={kb.name}
        status={<DictPill type='rul.kb_status' value={kb.status} />}
        sub={[kb.language, kb.rulebook_version, t('第 {{n}} 版', { n: kb.version_no })].join(' · ')}
        stats={[
          { label: whole ? t('段落') : t('小节'), value: kb.sections.length },
          { label: whole ? t('待确认的易错点和说明') : t('待确认的补丁卡'), value: `${pending} / ${kb.patches.length}` },
          { label: t('测试题'), value: kb.tests.length },
          { label: t('还要复核'), value: kb.to_review }
        ]}
        actions={
          <Space size={8}>
            {draft && (
              <Popconfirm content={t('删除这份草稿？测试题会一起删除')} onConfirm={() => drop.mutate(undefined, { onSuccess: () => onOpen(undefined) })}>
                <Button variant='outline' theme='danger'>
                  {t('删除草稿')}
                </Button>
              </Popconfirm>
            )}
            {!draft && (
              <Button variant='outline' loading={copy.isPending} onClick={() => copy.mutate(undefined, { onSuccess: (r) => onOpen(r.id) })}>
                {t('复制成草稿修改')}
              </Button>
            )}
            {draft && kb.tests.length > 0 && (
              <Button variant='outline' loading={testing.busy} onClick={testing.start}>
                {testing.busy ? t('测试中 {{n}}%', { n: testing.progress }) : t('重新测试')}
              </Button>
            )}
            {draft && (
              <Popconfirm
                content={t('发布后立刻用来回答顾客和店员的问题，原来的版本退役。')}
                onConfirm={() => publish.mutate(undefined, { onSettled: () => void qc.invalidateQueries({ queryKey: ['rul-status'] }) })}
              >
                <Button theme='primary' disabled={kb.blockers.length > 0 || testing.busy} loading={publish.isPending}>
                  {t('发布')}
                </Button>
              </Popconfirm>
            )}
          </Space>
        }
      />
      {draft && kb.blockers.length > 0 && <Alert theme='warning' message={t('现在还不能发布：{{why}}', { why: kb.blockers.map((b) => t(BLOCKER[b] ?? b)).join(t('；')) })} />}
      {testing.failed && <Alert theme='error' message={t('重新测试没有成功，可以在工作台的后台任务里查看原因')} />}
      {whole && kb.includes.length > 0 && (
        <Typography.Text theme='secondary'>
          {t('包含的扩展：{{list}}', { list: kb.includes.map((x) => (x.edition_id ? x.name : t('{{name}}（店里没有登记）', { name: x.name }))).join('、') })}
        </Typography.Text>
      )}
      <Tabs defaultValue={firstTab(kb)}>
        {whole && (
          <Tabs.TabPanel value='book' label={t('规则书')}>
            <Pages kb={kb} rows={book} draft={draft} title={t('规则书全文')} />
          </Tabs.TabPanel>
        )}
        {whole && official.length > 0 && (
          <Tabs.TabPanel value='official' label={t('勘误和官方问答')}>
            <Pages kb={kb} rows={official} draft={draft} title={t('勘误和官方问答')} />
          </Tabs.TabPanel>
        )}
        {whole && (
          <Tabs.TabPanel value='pitfalls' label={count(t('易错点'), pitfallsWaiting)}>
            <Pitfalls kb={kb} list={pitfalls} draft={draft} />
          </Tabs.TabPanel>
        )}
        {whole && (
          <Tabs.TabPanel value='terms' label={t('译名和叫法')}>
            <Terms kb={kb} draft={draft} />
          </Tabs.TabPanel>
        )}
        {whole && (
          <Tabs.TabPanel value='notes' label={count(t('本款说明'), notesWaiting)}>
            <Notes kb={kb} list={notes} draft={draft} />
          </Tabs.TabPanel>
        )}
        <Tabs.TabPanel value='tests' label={t('测试题')}>
          <Tests kb={kb} draft={draft} locked={testing.busy} />
        </Tabs.TabPanel>
        {!whole && (
          <Tabs.TabPanel value='patches' label={t('补丁卡')}>
            <Patches kb={kb} draft={draft} />
          </Tabs.TabPanel>
        )}
        {!whole && (
          <Tabs.TabPanel value='sections' label={t('小节')}>
            <Sections kb={kb} draft={draft} />
          </Tabs.TabPanel>
        )}
        {kb.figures.length > 0 && (
          <Tabs.TabPanel value='figures' label={undone ? t('图表（{{n}}）', { n: undone }) : t('图表')}>
            <Figures kb={kb} draft={draft} />
          </Tabs.TabPanel>
        )}
        <Tabs.TabPanel value='lesson' label={t('讲稿')}>
          <Lesson kb={kb} />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='words' label={whole ? t('常问问题') : t('叫法和常问问题')}>
          {!whole && <Terms kb={kb} draft={draft} />}
          <Questions kb={kb} draft={draft} />
        </Tabs.TabPanel>
      </Tabs>
    </Detail>
  )
}

/** 重新测试、起草讲稿是后台任务：跑完后刷新这份规则库 */
function useKbJob(id: string, on: boolean, what: 'rule-tests' | 'rule-lessons') {
  const { t } = useT()
  const qc = useQueryClient()
  const [job, setJob] = useState<string>()
  const { data: jobs = [] } = useQuery({
    queryKey: ['wb-jobs'],
    enabled: on,
    refetchInterval: job ? 3000 : false,
    queryFn: () => unwrap(api.GET('/api/v1/agt/wb/jobs'))
  })
  const cur = jobs.find((j) => j.id === job)
  const over = !!cur && !['QUEUED', 'RUNNING'].includes(cur.status)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (!over) return
    setFailed(cur?.status !== 'DONE')
    setJob(undefined)
    void qc.invalidateQueries({ queryKey: ['rul-kb', id] })
    void qc.invalidateQueries({ queryKey: LIST })
  }, [over, cur?.status, id, qc])
  const begin = useMutation({
    mutationFn: () => unwrap(api.POST(`/api/v1/agt/wb/${what}`, { body: { kb_id: id }, headers: { 'Idempotency-Key': crypto.randomUUID() } })),
    onSuccess: (j) => {
      setFailed(false)
      setJob(j.id)
      MessagePlugin.success(t('已开始，关掉页面也会继续'))
    },
    onError: (e) => {
      MessagePlugin.error(errorText(e))
    }
  })
  return { busy: begin.isPending || !!job, progress: cur?.progress ?? 0, failed, start: () => begin.mutate() }
}

// ---------- 测试题 ----------

function Tests({ kb, draft, locked }: { kb: Kb; draft: boolean; locked: boolean }) {
  const { t } = useT()
  const [all, setAll] = useState(false)
  const [adding, setAdding] = useState(false)
  // 复核后留在原位，不让题目在眼前消失；重新打开时只剩没看的
  const first = useRef(new Set(kb.tests.filter((x) => x.must_review && !x.reviewed).map((x) => x.id)))
  const list = all || !draft ? kb.tests : kb.tests.filter((x) => first.current.has(x.id) || (x.must_review && !x.reviewed))
  return (
    <Section
      title={all || !draft ? t('全部测试题') : t('要复核的测试题')}
      extra={
        <Space size={8}>
          {draft && (
            <Button variant='text' onClick={() => setAll(!all)}>
              {all ? t('只看要复核的') : t('看全部')}
            </Button>
          )}
          {draft && (
            <Button variant='text' theme='primary' onClick={() => setAdding(true)}>
              {t('加一道题')}
            </Button>
          )}
        </Space>
      }
    >
      <Typography.Text theme='secondary'>{t('每道题问 3 次，由模型按原文初步判分。所有易错点题和没答对的题都要您看过；判得不对就改判。')}</Typography.Text>
      {list.length === 0 && <Empty>{t('没有要复核的题')}</Empty>}
      {list.map((x) => (
        <TestRow key={x.id} kb={kb} x={x} can={draft && kb.tested && !locked} canDrop={draft && !locked} />
      ))}
      {adding && <TestDialog kb={kb} onClose={() => setAdding(false)} />}
    </Section>
  )
}

function TestRow({ kb, x, can, canDrop }: { kb: Kb; x: Test; can: boolean; canDrop: boolean }) {
  const { t } = useT()
  const [open, setOpen] = useState(false)
  const path = { params: { path: { kb_id: kb.id, test_id: x.id } } }
  const review = useKbWrite(kb.id, (grade: Grade | null) => unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/tests/{test_id}/review', { ...path, body: { grade } })))
  const drop = useKbWrite(kb.id, () => unwrap(api.DELETE('/api/v1/rul/kbs/{kb_id}/tests/{test_id}', path)))
  const grade = x.staff_grade ?? x.model_grade
  return (
    <div className='kb-item'>
      <div className='kb-item__head'>
        <b>
          {x.position}. {x.question}
        </b>
        <Pill>{dictLabel('rul.test_kind', x.kind)}</Pill>
        {grade && <DictPill type='rul.test_grade' value={grade} />}
        {x.reviewed && <Pill tone='green'>{t('已复核')}</Pill>}
        {x.must_review && !x.reviewed && <Pill tone='orange'>{t('要复核')}</Pill>}
      </div>
      <div>{t('标准答案：{{text}}', { text: x.expect })}</div>
      {distinct(x.answers).map((a, i) => (
        <AnswerView key={i} a={a.a} times={a.n} />
      ))}
      {x.model_note && <Typography.Text theme='secondary'>{t('模型的判断：{{text}}', { text: x.model_note })}</Typography.Text>}
      <div className='kb-item__head'>
        {x.refs.length > 0 && (
          <Button size='small' variant='text' onClick={() => setOpen(!open)}>
            {open ? t('收起原文') : t('看原文')}
          </Button>
        )}
        {can && x.model_grade && x.model_grade !== 'BROKEN' && (
          <>
            <Button size='small' theme='primary' variant='outline' loading={review.isPending} onClick={() => review.mutate(null)}>
              {t('判得对')}
            </Button>
            {GRADES.filter((g) => g !== grade).map((g) => (
              <Button key={g} size='small' variant='outline' disabled={review.isPending} onClick={() => review.mutate(g)}>
                {t('改判为：{{grade}}', { grade: dictLabel('rul.test_grade', g) })}
              </Button>
            ))}
          </>
        )}
        {canDrop && (
          <Popconfirm content={t('删掉这道题？删题后要重新测试')} onConfirm={() => drop.mutate(undefined)}>
            <Button size='small' variant='text' theme='danger'>
              {t('删题')}
            </Button>
          </Popconfirm>
        )}
      </div>
      {open && <Refs kb={kb} refs={x.refs} />}
    </div>
  )
}

type AnswerOut = Test['answers'][number]
/** 几次回答一样的合并成一条 */
function distinct(list: AnswerOut[]) {
  const out = new Map<string, { a: AnswerOut; n: number }>()
  for (const a of list) {
    const k = JSON.stringify(a)
    const old = out.get(k)
    if (old) old.n++
    else out.set(k, { a, n: 1 })
  }
  return [...out.values()]
}

function AnswerView({ a, times }: { a: Pick<AnswerOut, 'conclusion' | 'answer' | 'details' | 'cites'> & { reason?: string }; times?: number }) {
  const { t } = useT()
  const none = a.reason !== undefined && a.reason !== 'ANSWERED'
  return (
    <div className='kb-answer'>
      {times !== undefined && (
        <div>
          <Typography.Text theme='secondary'>{t('助手的回答（{{n}} 次）', { n: times })}</Typography.Text>
        </div>
      )}
      {none ? (
        <div>{t(NO_ANSWER[a.reason!] ?? a.reason!)}</div>
      ) : (
        <>
          <b>{a.conclusion}</b>
          <div>{a.answer}</div>
          {a.details.map((x, i) => (
            <div key={i}>
              {x.label}：{x.text}
            </div>
          ))}
          <Typography.Text theme='secondary'>{a.cites.join('、')}</Typography.Text>
        </>
      )}
    </div>
  )
}

/** 按编号显示小节或补丁卡的原文 */
function Refs({ kb, refs }: { kb: Kb; refs: string[] }) {
  return (
    <>
      {refs.map((code) => {
        const s = kb.sections.find((x) => x.code === code)
        const p = kb.patches.find((x) => x.code === code)
        return (
          <div key={code} className='kb-text'>
            <b>{[code, s ? extraTitle(s) : p?.basis].filter(Boolean).join(' · ')}</b>
            {'\n'}
            {s?.text ?? p?.text}
          </div>
        )
      })}
    </>
  )
}

// ---------- 补丁卡、小节、叫法 ----------

function Patches({ kb, draft }: { kb: Kb; draft: boolean }) {
  const { t } = useT()
  const [edit, setEdit] = useState<Patch | 'new'>()
  // 待确认的排前面
  const list = [...kb.patches].sort((a, b) => Number(b.status === 'PENDING') - Number(a.status === 'PENDING'))
  return (
    <Section
      title={t('补丁卡')}
      extra={
        draft && (
          <Button variant='text' theme='primary' onClick={() => setEdit('new')}>
            {t('加一张')}
          </Button>
        )
      }
    >
      <Typography.Text theme='secondary'>{t('补丁卡写勘误、官方问答和容易误解的规则，回答时和原文一起使用。"待确认"的不会用来回答，请对照原文后确认或删除。')}</Typography.Text>
      {list.length === 0 && <Empty>{t('没有补丁卡')}</Empty>}
      {list.map((p) => (
        <PatchRow key={p.code} kb={kb} p={p} draft={draft} onEdit={() => setEdit(p)} />
      ))}
      {edit && <PatchDialog kb={kb} patch={edit === 'new' ? undefined : edit} onClose={() => setEdit(undefined)} />}
    </Section>
  )
}

function PatchRow({ kb, p, draft, onEdit }: { kb: Kb; p: Patch; draft: boolean; onEdit: () => void }) {
  const { t } = useT()
  const [open, setOpen] = useState(false)
  const path = { params: { path: { kb_id: kb.id, code: p.code } } }
  const confirm = useKbWrite(kb.id, () =>
    unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/patches/{code}', { ...path, body: { kind: p.kind, text: p.text, basis: p.basis, sections: p.sections } }))
  )
  const drop = useKbWrite(kb.id, () => unwrap(api.DELETE('/api/v1/rul/kbs/{kb_id}/patches/{code}', path)))
  return (
    <div className='kb-item'>
      <div className='kb-item__head'>
        <b>{p.code}</b>
        <Pill>{dictLabel('rul.patch_kind', p.kind)}</Pill>
        <DictPill type='rul.patch_status' value={p.status} />
      </div>
      <div>{p.text}</div>
      {p.supersedes.map((x, i) => (
        <div key={i} className='kb-old'>
          {t('取代原文：{{text}}', { text: x })}
        </div>
      ))}
      <Typography.Text theme='secondary'>
        {t('依据：{{text}}', { text: p.basis })} · {t('{{level}} 级', { level: p.source_level })}
      </Typography.Text>
      <div className='kb-item__head'>
        <Button size='small' variant='text' onClick={() => setOpen(!open)}>
          {open ? t('收起原文') : t('看原文')}
        </Button>
        {draft && p.status === 'PENDING' && (
          <Button size='small' theme='primary' variant='outline' loading={confirm.isPending} onClick={() => confirm.mutate(undefined)}>
            {t('核对过，确认')}
          </Button>
        )}
        {draft && (
          <Button size='small' variant='outline' onClick={onEdit}>
            {t('修改')}
          </Button>
        )}
        {draft && (
          <Popconfirm content={t('删除这一条？')} onConfirm={() => drop.mutate(undefined)}>
            <Button size='small' variant='text' theme='danger'>
              {t('删除')}
            </Button>
          </Popconfirm>
        )}
      </div>
      {open && <Refs kb={kb} refs={p.sections} />}
    </div>
  )
}

// ---------- 整本规则的五样内容（S29） ----------

const AddButton = ({ onClick }: { onClick: () => void }) => {
  const { t } = useT()
  return (
    <Button variant='text' theme='primary' onClick={onClick}>
      {t('加一条')}
    </Button>
  )
}

/** 易错点：有依据且核对通过的直接用，店长只处理没通过的 */
function Pitfalls({ kb, list, draft }: { kb: Kb; list: Patch[]; draft: boolean }) {
  const { t } = useT()
  const [edit, setEdit] = useState<Patch | 'new'>()
  const [all, setAll] = useState(false)
  const waiting = list.filter((p) => p.status === 'PENDING')
  const rows = all || !draft ? list : waiting
  return (
    <Section
      title={all || !draft ? t('全部易错点') : t('要处理的易错点')}
      extra={
        draft && (
          <Space size={8}>
            <Button variant='text' onClick={() => setAll(!all)}>
              {all ? t('只看要处理的') : t('看全部 {{n}} 条', { n: list.length })}
            </Button>
            <AddButton onClick={() => setEdit('new')} />
          </Space>
        )
      }
    >
      <Typography.Text theme='secondary'>{t('核对通过的会直接用来回答。没通过的不会使用，请对照原文后确认、修改或删除。')}</Typography.Text>
      {rows.length === 0 && <Empty>{list.length ? t('没有要处理的易错点') : t('还没有易错点')}</Empty>}
      {rows.map((p) => (
        <PatchRow key={p.code} kb={kb} p={p} draft={draft} onEdit={() => setEdit(p)} />
      ))}
      {edit && <PatchDialog kb={kb} patch={edit === 'new' ? undefined : edit} onClose={() => setEdit(undefined)} />}
    </Section>
  )
}

/** 本款说明：资料互相矛盾、没写清楚的地方和本店的约定，逐条确认 */
function Notes({ kb, list, draft }: { kb: Kb; list: Patch[]; draft: boolean }) {
  const { t } = useT()
  const [edit, setEdit] = useState<Patch | 'new'>()
  const rows = [...list].sort((a, b) => Number(b.status === 'PENDING') - Number(a.status === 'PENDING'))
  return (
    <Section title={t('本款说明')} extra={draft && <AddButton onClick={() => setEdit('new')} />}>
      <Typography.Text theme='secondary'>
        {t('写规则书互相矛盾、没写清楚的地方，以及本店的约定。每条都要您确认，待确认的不会用来回答；用到本店的约定时，回答里会注明。')}
      </Typography.Text>
      {rows.length === 0 && <Empty>{t('还没有本款说明')}</Empty>}
      {rows.map((p) => (
        <PatchRow key={p.code} kb={kb} p={p} draft={draft} onEdit={() => setEdit(p)} />
      ))}
      {edit && <PatchDialog kb={kb} patch={edit === 'new' ? undefined : edit} kind='HOUSE' onClose={() => setEdit(undefined)} />}
    </Section>
  )
}

/** 规则书全文按页显示，方便对着规则书一页一页核对 */
function Pages({ kb, rows, draft, title }: { kb: Kb; rows: Kb['sections']; draft: boolean; title: string }) {
  const { t } = useT()
  const [edit, setEdit] = useState<Kb['sections'][number]>()
  const doc = new Map(kb.sources.map((s) => [s.doc, s.name]))
  const ext = new Map(kb.includes.map((x) => [x.key, x.name]))
  return (
    <Section title={title}>
      <Typography.Text theme='secondary'>{t('文字从规则书里原样取出。做过文字识别的页请对照规则书核对，有错字就改。')}</Typography.Text>
      {byPage(rows).map((p) => (
        <div key={p.key} className='kb-item'>
          <div className='kb-item__head'>
            <b>{`${doc.get(p.doc) ?? p.doc} · ${t('第 {{n}} 页', { n: p.page })}`}</b>
            {p.ext && <Pill>{t('扩展：{{name}}', { name: ext.get(p.ext) ?? p.ext })}</Pill>}
          </div>
          {p.rows.map((s) => (
            <div key={s.code} className='kb-seg'>
              <Typography.Text theme='secondary'>{s.code}</Typography.Text>
              <div className='kb-seg__text'>
                {extraTitle(s) && <b>{extraTitle(s)}</b>}
                <div>{s.text}</div>
              </div>
              {draft && (
                <Button size='small' variant='text' theme='primary' aria-label={t('修改 {{code}}', { code: s.code })} onClick={() => setEdit(s)}>
                  {t('修改')}
                </Button>
              )}
            </div>
          ))}
        </div>
      ))}
      {edit && <SectionDialog kb={kb} section={edit} onClose={() => setEdit(undefined)} />}
    </Section>
  )
}

/** 教学讲稿（S24b）：不影响问答，已发布的也能改；全部确认后顾客才能用 */
function Lesson({ kb }: { kb: Kb }) {
  const { t } = useT()
  const can = kb.status !== 'RETIRED'
  const [edit, setEdit] = useState<LessonStep | 'new'>()
  const job = useKbJob(kb.id, can, 'rule-lessons')
  const waiting = kb.lesson.filter((x) => !x.confirmed).length
  const draftButton = (
    <Button variant='text' theme='primary' loading={job.busy} onClick={kb.lesson.length ? undefined : job.start}>
      {job.busy ? t('起草中 {{n}}%', { n: job.progress }) : kb.lesson.length ? t('重新起草') : t('起草讲稿')}
    </Button>
  )
  return (
    <Section
      title={t('教学讲稿')}
      extra={
        can && (
          <Space size={8}>
            <Button variant='text' disabled={job.busy} onClick={() => setEdit('new')}>
              {t('加一段')}
            </Button>
            {kb.lesson.length > 0 && !job.busy ? (
              <Popconfirm content={t('重新起草会替换现在的全部段落，确认前顾客不能用。')} onConfirm={job.start}>
                {draftButton}
              </Popconfirm>
            ) : (
              draftButton
            )}
          </Space>
        )
      }
    >
      <Typography.Text theme='secondary'>
        {t('顾客说"教我们玩"时，先建议请店员教学，也可以按讲稿自己一段一段学。讲稿不影响规则问答，改了不用重新测试。起草由 AI 完成，请对照原文逐段确认。')}
      </Typography.Text>
      {job.failed && <Alert className='kb-alert' theme='error' message={t('起草没有成功，可以在工作台的后台任务里查看原因')} />}
      {kb.lesson.length > 0 &&
        (kb.lesson_ready ? (
          <Alert className='kb-alert' theme='success' message={kb.status === 'PUBLISHED' ? t('顾客现在可以用这份讲稿') : t('讲稿已齐，规则库发布后顾客可以用')} />
        ) : (
          <Alert
            className='kb-alert'
            theme='warning'
            message={[
              waiting > 0 && t('还有 {{n}} 段没有确认', { n: waiting }),
              kb.lesson_missing.length > 0 && t('还缺：{{list}}', { list: kb.lesson_missing.map((k) => dictLabel('rul.lesson_part', k)).join('、') })
            ]
              .filter(Boolean)
              .join(t('；'))}
          />
        ))}
      {kb.lesson.length === 0 && <Empty>{t('还没有讲稿，顾客只能请店员教学')}</Empty>}
      {kb.lesson.map((x) => (
        <LessonRow key={x.id} kb={kb} x={x} can={can && !job.busy} onEdit={() => setEdit(x)} />
      ))}
      {edit && <LessonDialog kb={kb} step={edit === 'new' ? undefined : edit} onClose={() => setEdit(undefined)} />}
    </Section>
  )
}

function LessonRow({ kb, x, can, onEdit }: { kb: Kb; x: LessonStep; can: boolean; onEdit: () => void }) {
  const { t } = useT()
  const [open, setOpen] = useState(false)
  const path = { params: { path: { kb_id: kb.id, step_id: x.id } } }
  const confirm = useKbWrite(kb.id, () =>
    unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/lesson/{step_id}', { ...path, body: { kind: x.kind, title: x.title, text: x.text, refs: x.refs } }))
  )
  const drop = useKbWrite(kb.id, () => unwrap(api.DELETE('/api/v1/rul/kbs/{kb_id}/lesson/{step_id}', path)))
  return (
    <div className='kb-item'>
      <div className='kb-item__head'>
        <b>{x.title}</b>
        <Pill>{dictLabel('rul.lesson_part', x.kind)}</Pill>
        {x.confirmed ? <Pill tone='green'>{t('已确认')}</Pill> : <Pill tone='orange'>{t('待确认')}</Pill>}
      </div>
      <div className='kb-lesson'>{x.text}</div>
      {!x.confirmed && x.note && <div className='kb-warn'>{t('请留意：{{text}}', { text: t(LESSON_NOTE[x.note] ?? x.note) })}</div>}
      <div className='kb-item__head'>
        <Button size='small' variant='text' onClick={() => setOpen(!open)}>
          {open ? t('收起原文') : t('看原文')}
        </Button>
        {can && !x.confirmed && (
          <Button size='small' theme='primary' variant='outline' loading={confirm.isPending} onClick={() => confirm.mutate(undefined)}>
            {t('核对过，确认')}
          </Button>
        )}
        {can && (
          <Button size='small' variant='outline' onClick={onEdit}>
            {t('修改')}
          </Button>
        )}
        {can && (
          <Popconfirm content={t('删除这一段？')} onConfirm={() => drop.mutate(undefined)}>
            <Button size='small' variant='text' theme='danger'>
              {t('删除')}
            </Button>
          </Popconfirm>
        )}
      </div>
      {open && <Refs kb={kb} refs={x.refs} />}
    </div>
  )
}

function Sections({ kb, draft }: { kb: Kb; draft: boolean }) {
  const { t } = useT()
  const [edit, setEdit] = useState<Kb['sections'][number]>()
  const doc = new Map(kb.sources.map((s) => [s.doc, s.name]))
  return (
    <Section title={t('规则书小节')}>
      <Typography.Text theme='secondary'>{t('文字从规则书里原样取出。做过文字识别的页请对照规则书核对，有错字就改。')}</Typography.Text>
      {kb.sections.map((s) => (
        <div key={s.code} className='kb-item'>
          <div className='kb-item__head'>
            <b>{`${s.code} · ${sectionName(s)}`}</b>
            <Typography.Text theme='secondary'>{`${doc.get(s.doc) ?? s.doc} · ${t('第 {{n}} 页', { n: s.page })}`}</Typography.Text>
            {draft && s.covers.length === 0 && (
              <Button size='small' variant='text' theme='primary' onClick={() => setEdit(s)}>
                {t('修改')}
              </Button>
            )}
          </div>
          {s.covers.length > 0 ? (
            <Typography.Text theme='secondary'>{t('由 {{list}} 合并而成，改了那几节会跟着更新', { list: s.covers.join('、') })}</Typography.Text>
          ) : (
            <div className='kb-text'>{s.text}</div>
          )}
        </div>
      ))}
      {edit && <SectionDialog kb={kb} section={edit} onClose={() => setEdit(undefined)} />}
    </Section>
  )
}

/** 识别时跳过的插图、容易错行的表格（S24c）：全部处理完才能发布 */
function Figures({ kb, draft }: { kb: Kb; draft: boolean }) {
  const { t } = useT()
  const [edit, setEdit] = useState<Figure>()
  return (
    <Section title={t('要核对的图表')}>
      <Typography.Text theme='secondary'>
        {t('这里列出没有读到文字的较大图片，和识别后容易错行的表格。有规则内容的请补录，表格请逐格核对；只是装饰的标为不用补录。较小的图片和画在整页底图里的表格不会列出，发布前请对照原书。补录后要重新测试，建议再加几道问到表里数字的测试题。')}
      </Typography.Text>
      {kb.figures.map((x) => (
        <FigureRow key={x.id} kb={kb} x={x} draft={draft} onAdd={() => setEdit(x)} />
      ))}
      {edit && <FigureDialog kb={kb} figure={edit} image={<FigureImage kb={kb} id={edit.id} />} onClose={() => setEdit(undefined)} />}
    </Section>
  )
}

function FigureRow({ kb, x, draft, onAdd }: { kb: Kb; x: Figure; draft: boolean; onAdd: () => void }) {
  const { t } = useT()
  const qc = useQueryClient()
  const done = useKbWrite(kb.id, () => unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/figures/{figure_id}', { params: { path: { kb_id: kb.id, figure_id: x.id } }, body: {} })))
  const read = useMutation({
    mutationFn: () => unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/figures/{figure_id}/read', { params: { path: { kb_id: kb.id, figure_id: x.id } } })),
    onSuccess: (next) => {
      qc.setQueryData(['rul-kb', kb.id], next)
      if (next.figures.find((f) => f.id === x.id)?.text) MessagePlugin.success(t('识别好了，点"补录"对照截图修改'))
      else MessagePlugin.info(t('图里没有认出文字'))
    },
    onError: (e) => {
      MessagePlugin.error(errorText(e))
    }
  })
  const doc = kb.sources.find((s) => s.doc === x.doc)?.name ?? x.doc
  return (
    <div className='kb-item'>
      <div className='kb-item__head'>
        <b>{`${doc} · ${t('第 {{n}} 页', { n: x.page })}`}</b>
        <Pill>{x.is_table ? t('表格') : t('插图')}</Pill>
        {x.status ? <Pill tone='green'>{x.status === 'ADDED' ? t('已补录') : t('已处理')}</Pill> : <Pill tone='orange'>{t('待处理')}</Pill>}
      </div>
      <FigureImage kb={kb} id={x.id} />
      {x.is_table ? (
        <>
          <div className='kb-text'>{x.text}</div>
          <Typography.Text theme='secondary'>{isWhole(kb) ? t('这张表已经读进规则书全文。有错请到"规则书"里改，改好再点核对过。') : t('这张表已经读进小节。有错请到"小节"里改，改好再点核对过。')}</Typography.Text>
        </>
      ) : (
        !x.text && !x.status && <Typography.Text theme='secondary'>{t('没有识别草稿。可以点"识别"（按一页计费），或直接对照截图补录')}</Typography.Text>
      )}
      {draft && x.status !== 'ADDED' && (
        <div className='kb-item__head'>
          {!x.is_table && (
            <Button size='small' theme='primary' variant='outline' onClick={onAdd}>
              {t('补录')}
            </Button>
          )}
          {!x.is_table && !x.status && !x.text && (
            <Button size='small' variant='outline' loading={read.isPending} onClick={() => read.mutate()}>
              {t('识别')}
            </Button>
          )}
          {!x.status && (
            <Button size='small' variant='outline' loading={done.isPending} onClick={() => done.mutate(undefined)}>
              {x.is_table ? t('核对过，没有错') : t('不用补录')}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

function FigureImage({ kb, id }: { kb: Kb; id: string }) {
  const { t } = useT()
  const { data, isError } = useQuery({
    queryKey: ['rul-figure', id],
    staleTime: Infinity,
    retry: false,
    queryFn: async () => (await unwrap(api.GET('/api/v1/rul/kbs/{kb_id}/figures/{figure_id}/image', { params: { path: { kb_id: kb.id, figure_id: id } }, parseAs: 'blob' }))) as unknown as Blob
  })
  const [src, setSrc] = useState<string>()
  useEffect(() => {
    if (!data) return
    const url = URL.createObjectURL(data)
    setSrc(url)
    return () => URL.revokeObjectURL(url)
  }, [data])
  if (isError) return <Typography.Text theme='secondary'>{t('规则书文件已删除，请对照纸质规则书')}</Typography.Text>
  return src ? <img className='kb-figure' src={src} alt={t('规则书截图')} /> : null
}

const EditButton = ({ onClick }: { onClick: () => void }) => {
  const { t } = useT()
  return (
    <Button variant='text' theme='primary' onClick={onClick}>
      {t('修改')}
    </Button>
  )
}

function Terms({ kb, draft }: { kb: Kb; draft: boolean }) {
  const { t } = useT()
  const [edit, setEdit] = useState(false)
  return (
    <>
      <Section title={isWhole(kb) ? t('译名和叫法') : t('顾客的叫法')} extra={draft && <EditButton onClick={() => setEdit(true)} />}>
        {isWhole(kb) && <Typography.Text theme='secondary'>{t('左边是中文名或顾客的叫法，右边是规则书里的写法。请看一遍有没有对错的。')}</Typography.Text>}
        {kb.synonyms.length === 0 && <Empty>{t('还没有')}</Empty>}
        {kb.synonyms.map((s, i) => (
          <div key={i}>{`${s.aliases.join('、')} → ${s.term}`}</div>
        ))}
      </Section>
      {edit && <SynonymsDialog kb={kb} onClose={() => setEdit(false)} />}
    </>
  )
}

function Questions({ kb, draft }: { kb: Kb; draft: boolean }) {
  const { t } = useT()
  const [edit, setEdit] = useState(false)
  return (
    <>
      <Section title={t('常问问题')} extra={draft && <EditButton onClick={() => setEdit(true)} />}>
        {(kb.questions ?? []).length === 0 && <Empty>{t('还没有')}</Empty>}
        {kb.questions.map((q, i) => (
          <div key={i}>
            {q.text} <Typography.Text theme='secondary'>{q.refs.join('、')}</Typography.Text>
          </div>
        ))}
      </Section>
      {edit && <QuestionsDialog kb={kb} onClose={() => setEdit(false)} />}
    </>
  )
}

// ---------- 反馈 ----------

function FeedbackList({ rows, onOpen }: { rows: Feedback[]; onOpen: (id: string) => void }) {
  const { t } = useT()
  const [adding, setAdding] = useState<Feedback>()
  const dismiss = useWrite(
    (id: string) => unwrap(api.POST('/api/v1/rul/feedback/{message_id}', { params: { path: { message_id: id } }, body: { test: null } })),
    [['rul-feedback']],
    t('已处理')
  )
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Text theme='secondary'>{t('顾客和店员点了"答得不对"的回答，不显示是谁问的。确实答错的，加成测试题，下一版就会测到。')}</Typography.Text>
      {rows.length === 0 && <Empty>{t('没有要处理的反馈')}</Empty>}
      {rows.map((x) => (
        <div key={x.id} className='kb-item'>
          <div className='kb-item__head'>
            <b>{x.question}</b>
            <Pill>{x.game}</Pill>
            {x.reason && <Pill tone='orange'>{t(REASON[x.reason])}</Pill>}
          </div>
          <AnswerView a={{ ...x, reason: x.result ?? undefined }} />
          <Typography.Text theme='secondary'>{fmtTime(x.created_at)}</Typography.Text>
          <Space size={8}>
            <Button size='small' theme='primary' variant='outline' onClick={() => setAdding(x)}>
              {t('加入测试题')}
            </Button>
            <Button size='small' variant='outline' loading={dismiss.isPending} onClick={() => dismiss.mutate(x.id)}>
              {t('回答没问题')}
            </Button>
          </Space>
        </div>
      ))}
      {adding && <FeedbackTest x={adding} onClose={() => setAdding(undefined)} onOpen={onOpen} />}
    </Space>
  )
}

function FeedbackTest({ x, onClose, onOpen }: { x: Feedback; onClose: () => void; onOpen: (id: string) => void }) {
  const { data: kb } = useQuery({ queryKey: ['rul-kb', x.kb_id], queryFn: () => unwrap(api.GET('/api/v1/rul/kbs/{kb_id}', pathOf(x.kb_id))) })
  return kb ? <TestDialog kb={kb} feedback={x} onClose={onClose} onAdded={onOpen} /> : null
}
