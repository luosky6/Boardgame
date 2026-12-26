/** 规则库的“讲解”页签（S31，RUL-04）：角色、单元、排序、预览、缺项和学完测试 */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Alert, Button, Input, InputNumber, Popconfirm, Select, Space, Textarea, Typography } from 'tdesign-react'
import { dictLabel, lessonLength } from '@boardgame/labels'
import { api, unwrap, type Schemas } from '../../api'
import { Empty, Pill, Section } from '../../components/Detail'
import { DictPill } from '../../dicts'
import { N_, useT } from '../../i18n'
import { Refs, useKbJob, useKbWrite, type Kb } from './RuleLibrary'
import { Field, Form, KindPicker, RefPicker } from './RuleLibraryForms'
import LessonArt, { useArt } from './LessonArt'
import LessonText from './LessonText'
import { gaps, moved, playersOf } from './lessonView'

type Unit = Schemas['KbLessonOut']
type Edit = Schemas['LessonEdit']
type Role = Schemas['RoleFile']
type Check = Schemas['LessonCheckOut']

/** 要店长留意的原因；其他值是独立核对写的说明 */
const NOTE: Record<string, string> = {
  NUMBER: N_('有数字在依据里找不到'),
  CHANGED: N_('依据的内容改过'),
  TEST: N_('学完测试里答错了，可能写错或没写清楚'),
  UNSURE: N_('独立核对没有明确通过')
}
const ISSUE: Record<string, string> = {
  NO_SOLO: N_('没有写单人玩法，单人时只能请店员'),
  WAITING: N_('有开局前的单元没确认'),
  TOO_MANY: N_('开局前超过 16 个单元，建议合并'),
  TOO_LONG: N_('开局前合计超过 2500 字，建议精简')
}

const path = (kb: Kb) => ({ params: { path: { kb_id: kb.id } } })
const bodyOf = (x: Unit): Edit => ({ kind: x.kind, stage: x.stage, title: x.title, trigger: x.trigger, when: x.when, text: x.text, example: x.example, refs: x.refs })

export function Lesson({ kb }: { kb: Kb }) {
  const { t } = useT()
  const qc = useQueryClient()
  const can = kb.status !== 'RETIRED'
  const [edit, setEdit] = useState<Unit | 'new'>()
  const [roles, setRoles] = useState(false)
  const [only, setOnly] = useState<string[]>()
  const refresh = () => void qc.invalidateQueries({ queryKey: ['rul-lesson-check', kb.id] })
  const job = useKbJob(kb.id, can, 'rule-lessons', refresh)
  const quiz = useKbJob(kb.id, can, 'rule-quizzes', refresh)
  const busy = job.busy || quiz.busy
  const { data: check } = useQuery({
    // 内容变了就重新检查
    queryKey: ['rul-lesson-check', kb.id, kb.lesson.map((x) => [x.id, x.confirmed, x.stage, x.when, x.text.length]), kb.roles.length],
    queryFn: () => unwrap(api.GET('/api/v1/rul/kbs/{kb_id}/lesson-check', path(kb)))
  })
  const order = useKbWrite(kb.id, (ids: string[]) => unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/lesson-order', { ...path(kb), body: { ids } })))
  const ids = kb.lesson.map((x) => x.id)
  const rows = only ? only.flatMap((id) => kb.lesson.filter((x) => x.id === id)) : kb.lesson
  const draftButton = (
    <Button variant='text' theme='primary' loading={job.busy} disabled={quiz.busy} onClick={kb.lesson.length ? undefined : job.start}>
      {job.busy ? t('起草中 {{n}}%', { n: job.progress }) : kb.lesson.length ? t('重新起草') : t('起草讲解')}
    </Button>
  )
  return (
    <>
      <Section
        title={t('玩家角色')}
        extra={
          can && (
            <Button variant='text' theme='primary' disabled={busy} onClick={() => setRoles(true)}>
              {t('修改')}
            </Button>
          )
        }
      >
        <Typography.Text theme='secondary'>{t('每个玩家的角色或派系不同时才需要写；没有差别就留空。')}</Typography.Text>
        {kb.roles.length === 0 && <Empty>{t('这款没有角色差别')}</Empty>}
        {kb.roles.map((r) => (
          <div key={r.code} className='kb-item__head'>
            <b>{r.name}</b>
            <Typography.Text theme='secondary'>{r.trait}</Typography.Text>
            {r.level && <Pill>{t('难度 {{n}}', { n: r.level })}</Pill>}
            {r.ext && <Pill>{t('扩展：{{name}}', { name: kb.includes.find((x) => x.key === r.ext)?.name ?? r.ext })}</Pill>}
          </div>
        ))}
      </Section>
      <Section
        title={t('讲解单元')}
        extra={
          can && (
            <Space size={8}>
              <Button variant='text' disabled={busy} onClick={() => setEdit('new')}>
                {t('加一个')}
              </Button>
              {kb.lesson.length > 0 && !busy ? (
                <Popconfirm content={t('重新起草会替换现在的全部单元和角色，确认前顾客不能用。')} onConfirm={job.start}>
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
          {t('顾客点"初次教学"时，按本桌的人数、扩展和角色挑出适用的单元逐个显示。每个单元只讲一件事。讲解不影响规则问答，改了不用重新测试。请对照原文逐个确认。')}
        </Typography.Text>
        {(job.failed || quiz.failed) && <Alert className='kb-alert' theme='error' message={t('没有成功，可以在工作台的后台任务里查看原因')} />}
        {check && kb.lesson.length > 0 && <CheckView kb={kb} check={check} />}
        {kb.lesson.length === 0 && <Empty>{t('还没有讲解，顾客只能请店员教学')}</Empty>}
        {kb.lesson.length > 0 && <Preview kb={kb} onShow={setOnly} />}
        {rows.map((x) => (
          <UnitRow
            key={x.id}
            kb={kb}
            x={x}
            can={can && !busy}
            stat={check?.stats.find((s) => s.id === x.id)}
            onEdit={() => setEdit(x)}
            onMove={only || order.isPending ? undefined : (by) => order.mutate(moved(ids, x.id, by))}
          />
        ))}
      </Section>
      {kb.lesson.length > 0 && <LessonArt id={kb.id} can={can} />}
      {check && kb.lesson.length > 0 && (
        <Section
          title={t('学完测试')}
          extra={
            can && (
              <Button variant='text' theme='primary' loading={quiz.busy} disabled={job.busy} onClick={quiz.start}>
                {quiz.busy ? t('测试中 {{n}}%', { n: quiz.progress }) : t('开始测试')}
              </Button>
            )
          }
        >
          <Typography.Text theme='secondary'>{t('模型只看开局前的单元作答，不看规则书。答错表示写错或没写清楚，相关单元会退回待确认；没答到表示漏讲。会产生模型费用，不影响规则库发布。')}</Typography.Text>
          {check.tests.length === 0 && <Empty>{t('还没有测过')}</Empty>}
          {check.tests.map((x) => (
            <div key={x.id} className='kb-item'>
              <div className='kb-item__head'>
                <b>{x.question}</b>
                {x.grade && <DictPill type='rul.test_grade' value={x.grade} />}
              </div>
              <div>{t('标准答案：{{text}}', { text: x.expect })}</div>
              {x.grade && <div>{x.answer ? t('学完后的回答：{{text}}', { text: x.answer }) : t('看完讲解还是答不出来')}</div>}
              {x.note && <Typography.Text theme='secondary'>{t('模型的判断：{{text}}', { text: x.note })}</Typography.Text>}
            </div>
          ))}
        </Section>
      )}
      {edit && <UnitDialog kb={kb} unit={edit === 'new' ? undefined : edit} onClose={() => setEdit(undefined)} />}
      {roles && <RolesDialog kb={kb} onClose={() => setRoles(false)} />}
    </>
  )
}

function CheckView({ kb, check }: { kb: Kb; check: Check }) {
  const { t } = useT()
  const found = gaps(check.rows)
  const say = (code: string) => (code.startsWith('MISSING_') ? t('缺{{kind}}', { kind: dictLabel('rul.lesson_part', code.slice(8)) }) : t(ISSUE[code] ?? code))
  const lines = found.map((x) => `${t('{{n}} 人', { n: x.players })} · ${x.exts.length ? x.exts.join('、') : t('不带扩展')}：${x.issues.map(say).join(t('；'))}`)
  if (check.roles_waiting.length) lines.push(t('这些角色还没有可用的讲解：{{list}}', { list: check.roles_waiting.join('、') }))
  const wait = kb.lesson.filter((x) => !x.confirmed)
  if (wait.length && kb.lesson_ready) lines.unshift(t('待确认 {{n}} 段，确认前顾客看不到，由店员讲：{{list}}', { n: wait.length, list: wait.map((x) => x.title).join('、') }))
  const state = kb.lesson_ready ? (kb.status === 'PUBLISHED' ? t('顾客现在可以用') : t('发布规则库后顾客可以用')) : t('现在没有一种人数能学，顾客只能请店员教学')
  return (
    <Alert
      className='kb-alert'
      theme={!kb.lesson_ready ? 'warning' : lines.length ? 'info' : 'success'}
      message={
        <>
          <div>{state}</div>
          {lines.map((x) => (
            <div key={x}>{x}</div>
          ))}
        </>
      }
    />
  )
}

/** 按路线预览：顾客看到哪些单元、什么顺序 */
function Preview({ kb, onShow }: { kb: Kb; onShow: (ids: string[] | undefined) => void }) {
  const { t } = useT()
  const [players, setPlayers] = useState<number>()
  const [exts, setExts] = useState<string[]>([])
  const [role, setRole] = useState<string>()
  const show = useKbPreview(kb, onShow)
  const go = (p: number | undefined, e: string[], r: string | undefined) => {
    setPlayers(p)
    setExts(e)
    setRole(r)
    if (p) show({ players: p, exts: e, role: r ?? null })
    else onShow(undefined)
  }
  return (
    <div className='kb-row kb-preview'>
      <Typography.Text theme='secondary'>{t('按路线预览')}</Typography.Text>
      <Select
        clearable
        placeholder={t('人数')}
        value={players}
        options={Array.from({ length: 12 }, (_, i) => ({ value: i + 1, label: t('{{n}} 人', { n: i + 1 }) }))}
        onChange={(v) => go((v as number) || undefined, exts, role)}
      />
      {kb.includes.length > 0 && (
        <Select multiple placeholder={t('不带扩展')} value={exts} options={kb.includes.map((x) => ({ value: x.key, label: x.name }))} onChange={(v) => go(players, v as string[], role)} />
      )}
      {kb.roles.length > 0 && (
        <Select clearable placeholder={t('还没定角色')} value={role} options={kb.roles.map((x) => ({ value: x.code, label: x.name }))} onChange={(v) => go(players, exts, (v as string) || undefined)} />
      )}
    </div>
  )
}

function useKbPreview(kb: Kb, onShow: (ids: string[] | undefined) => void) {
  return (body: Schemas['LessonAt']) =>
    void unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/lesson-preview', { ...path(kb), body }))
      .then((r) => onShow(r.ids))
      .catch(() => onShow(undefined))
}

function useWhenText(kb: Kb) {
  const { t } = useT()
  const ext = (k: string) => kb.includes.find((x) => x.key === k)?.name ?? k
  return (x: Pick<Unit, 'when'>): string[] => {
    const w = x.when
    const p = playersOf(w)
    return [
      p && (p.min && p.max ? t('{{n}} 人', { n: p.min === p.max ? p.min : `${p.min}~${p.max}` }) : p.min ? t('{{n}} 人起', { n: p.min }) : t('最多 {{n}} 人', { n: p.max })),
      ...(w.exts ?? []).map((k) => t('要有 {{name}}', { name: ext(k) })),
      ...(w.not_exts ?? []).map((k) => t('没有 {{name}} 时', { name: ext(k) })),
      ...(w.roles ?? []).map((k) => kb.roles.find((r) => r.code === k)?.name ?? k)
    ].filter((s): s is string => !!s)
  }
}

function UnitRow(props: { kb: Kb; x: Unit; can: boolean; stat?: Check['stats'][number]; onEdit: () => void; onMove?: (by: -1 | 1) => void }) {
  const { kb, x, can, stat, onEdit, onMove } = props
  const { t } = useT()
  const [open, setOpen] = useState(false)
  const whenText = useWhenText(kb)
  const { art } = useArt(kb.id)
  const at = { params: { path: { kb_id: kb.id, step_id: x.id } } }
  const confirm = useKbWrite(kb.id, () => unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/lesson/{step_id}', { ...at, body: bodyOf(x) })))
  const drop = useKbWrite(kb.id, () => unwrap(api.DELETE('/api/v1/rul/kbs/{kb_id}/lesson/{step_id}', at)))
  return (
    <div className='kb-item'>
      <div className='kb-item__head'>
        <b>{x.title}</b>
        <Pill>{dictLabel('rul.lesson_stage', x.stage)}</Pill>
        {x.kind !== 'ROLE' && <Pill>{dictLabel('rul.lesson_part', x.kind)}</Pill>}
        {whenText(x).map((s) => (
          <Pill key={s} tone='violet'>
            {s}
          </Pill>
        ))}
        {x.confirmed ? <Pill tone='green'>{t('已确认')}</Pill> : <Pill tone='orange'>{t('待确认')}</Pill>}
      </div>
      {x.trigger && <Typography.Text theme='secondary'>{t('什么时候看：{{text}}', { text: x.trigger })}</Typography.Text>}
      <LessonText text={x.text} art={art} />
      {x.example && (
        <div className='kb-text'>
          {t('例子：{{text}}', { text: '' })}
          <LessonText text={x.example} art={art} />
        </div>
      )}
      {!x.confirmed && x.note && <div className='kb-warn'>{t('请留意：{{text}}', { text: NOTE[x.note] ? t(NOTE[x.note]) : x.note })}</div>}
      {stat && (
        <Typography.Text theme='secondary'>
          {t('近 30 天：看过 {{a}} 次，看例子 {{b}} 次，中途提问 {{c}} 次，请店员 {{d}} 次', { a: stat.seen, b: stat.example, c: stat.asked, d: stat.staff })}
        </Typography.Text>
      )}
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
        {can && onMove && (
          <>
            <Button size='small' variant='text' aria-label={t('上移 {{name}}', { name: x.title })} onClick={() => onMove(-1)}>
              {t('上移')}
            </Button>
            <Button size='small' variant='text' aria-label={t('下移 {{name}}', { name: x.title })} onClick={() => onMove(1)}>
              {t('下移')}
            </Button>
          </>
        )}
        {can && (
          <Popconfirm content={t('删除这个单元？')} onConfirm={() => drop.mutate(undefined)}>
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

const EMPTY: Edit = { kind: 'GOAL', stage: 'OPENING', title: '', trigger: null, when: {}, text: '', example: null, refs: [] }

/** 角色单元只分"角色"和"第一回合"两种 */
const COMMON: Edit['kind'][] = ['GOAL', 'SETUP', 'TURN', 'ACTION', 'END', 'PITFALL']

function UnitDialog({ kb, unit, onClose }: { kb: Kb; unit?: Unit; onClose: () => void }) {
  const { t } = useT()
  const { art } = useArt(kb.id)
  const [f, setF] = useState<Edit>(unit ? bodyOf(unit) : EMPTY)
  const w = f.when ?? {}
  const when = (p: Partial<typeof w>) => setF({ ...f, when: { ...w, ...p } })
  const stage = f.stage ?? 'OPENING'
  const max = stage === 'OPENING' ? 200 : 300
  // 换时机时去掉不该有的字段，和后端的检查一致
  const setStage = (s: NonNullable<Edit['stage']>) =>
    setF({ ...f, stage: s, kind: s === 'ROLE' ? (f.kind === 'DEMO' ? 'DEMO' : 'ROLE') : f.kind === 'ROLE' ? 'ACTION' : f.kind, trigger: s === 'LATER' ? (f.trigger ?? '') : null, when: { ...w, roles: s === 'ROLE' ? w.roles : [] } })
  const body = { ...f, example: f.example?.trim() ? f.example : null }
  const save = useKbWrite(
    kb.id,
    () =>
      unit
        ? unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/lesson/{step_id}', { params: { path: { kb_id: kb.id, step_id: unit.id } }, body }))
        : unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/lesson', { ...path(kb), body })),
    onClose
  )
  const ok =
    !!f.title.trim() && !!f.text.trim() && lessonLength(f.text) > 0 && lessonLength(f.text) <= max && f.refs.length > 0 && (stage !== 'LATER' || !!f.trigger?.trim()) && (stage !== 'ROLE' || !!w.roles?.length)
  const exts = kb.includes.map((x) => ({ value: x.key, label: x.name }))
  return (
    <Form title={unit ? t('修改讲解单元') : t('加一个讲解单元')} busy={save.isPending} ok={ok} onSave={() => save.mutate(undefined)} onClose={onClose} width={720}>
      <Field label={t('时机：主要机制都放开局前，少见的例外放用到再看')}>
        <KindPicker type='rul.lesson_stage' value={stage} hide={kb.roles.length ? undefined : 'ROLE'} onChange={setStage} />
      </Field>
      {stage === 'ROLE' ? (
        <Field label={t('玩家角色')}>
          <Select multiple value={w.roles ?? []} options={kb.roles.map((r) => ({ value: r.code, label: r.name }))} onChange={(v) => when({ roles: v as string[] })} />
        </Field>
      ) : null}
      <Field label={t('种类')}>
        <KindPicker type='rul.lesson_part' value={f.kind} hide={stage === 'ROLE' ? COMMON : 'ROLE'} onChange={(kind) => setF({ ...f, kind })} />
      </Field>
      {stage === 'LATER' && (
        <Field label={t('什么时候看：写玩家看得见的情况，例如 有人的标记走到头')}>
          <Input value={f.trigger ?? ''} maxlength={40} onChange={(trigger) => setF({ ...f, trigger })} />
        </Field>
      )}
      <Field label={t('标题')}>
        <Input value={f.title} maxlength={30} onChange={(title) => setF({ ...f, title })} />
      </Field>
      <Field label={t('内容（{{n}}/{{max}} 字），先说做什么，再说为什么', { n: lessonLength(f.text), max })}>
        <Textarea value={f.text} maxlength={2400} autosize={{ minRows: 4, maxRows: 12 }} onChange={(text) => setF({ ...f, text })} />
        <Typography.Text theme='secondary'>{t('行首写 ① 是步骤，· 是要点，！ 是提醒；一行里用 ｜ 分开是表格；▦ 甲 ★ 乙 是示意图，★ 表示刚放的；▶ 牌 8 [9]｜8点｜暗牌不算 是动画的一个画面。显示效果：')}</Typography.Text>
        <LessonText text={f.text} art={art} />
      </Field>
      <Field label={t('例子（可不填）：涉及计算、位置或连锁步骤时要有')}>
        <Textarea value={f.example ?? ''} maxlength={200} autosize={{ minRows: 2, maxRows: 6 }} onChange={(example) => setF({ ...f, example })} />
      </Field>
      <Field label={t('适用人数（不填表示都适用）')}>
        <div className='kb-row'>
          <InputNumber theme='column' min={1} max={20} allowInputOverLimit={false} placeholder={t('最少')} value={w.min_players ?? undefined} onChange={(v) => when({ min_players: (v as number) || null })} />
          <span>~</span>
          <InputNumber theme='column' min={1} max={20} allowInputOverLimit={false} placeholder={t('最多')} value={w.max_players ?? undefined} onChange={(v) => when({ max_players: (v as number) || null })} />
        </div>
      </Field>
      {exts.length > 0 && (
        <>
          <Field label={t('要有这些扩展才适用')}>
            <Select multiple value={w.exts ?? []} options={exts} onChange={(v) => when({ exts: v as string[] })} />
          </Field>
          <Field label={t('有这些扩展就不适用')}>
            <Select multiple value={w.not_exts ?? []} options={exts} onChange={(v) => when({ not_exts: v as string[] })} />
          </Field>
        </>
      )}
      <Field label={t('依据')}>
        <RefPicker kb={kb} max={10} value={f.refs} onChange={(refs) => setF({ ...f, refs })} />
      </Field>
      <Typography.Text theme='secondary'>{t('保存就表示您已核对过。')}</Typography.Text>
    </Form>
  )
}

function RolesDialog({ kb, onClose }: { kb: Kb; onClose: () => void }) {
  const { t } = useT()
  const [rows, setRows] = useState<Role[]>(kb.roles)
  const set = (i: number, p: Partial<Role>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...p } : r)))
  const save = useKbWrite(kb.id, () => unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/roles', { ...path(kb), body: { roles: rows } })), onClose)
  // 编号只在内部用，自动取没用过的
  const add = () => {
    const used = new Set(rows.map((r) => r.code))
    let n = rows.length + 1
    while (used.has(`C${n}`)) n++
    setRows([...rows, { code: `C${n}`, name: '', ext: null, trait: '', level: null }])
  }
  return (
    <Form title={t('玩家角色')} busy={save.isPending} ok={rows.every((r) => !!r.name.trim())} onSave={() => save.mutate(undefined)} onClose={onClose} width={860}>
      {rows.map((r, i) => (
        <div key={r.code} className='kb-row'>
          <Input value={r.name} maxlength={30} placeholder={t('名称')} onChange={(name) => set(i, { name })} />
          <Input value={r.trait} maxlength={60} placeholder={t('一句话特点')} onChange={(trait) => set(i, { trait })} />
          <Select clearable placeholder={t('上手难度')} value={r.level ?? undefined} options={[1, 2, 3].map((n) => ({ value: n, label: t('难度 {{n}}', { n }) }))} onChange={(v) => set(i, { level: (v as number) || null })} />
          {kb.includes.length > 0 && (
            <Select clearable placeholder={t('基础版')} value={r.ext ?? undefined} options={kb.includes.map((x) => ({ value: x.key, label: x.name }))} onChange={(v) => set(i, { ext: (v as string) || null })} />
          )}
          <Button variant='text' theme='danger' onClick={() => setRows(rows.filter((_, j) => j !== i))}>
            {t('删除')}
          </Button>
        </div>
      ))}
      <Button variant='outline' onClick={add}>
        {t('加一个')}
      </Button>
    </Form>
  )
}
