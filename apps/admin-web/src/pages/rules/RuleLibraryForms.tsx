/** 规则库的编辑弹窗（S24c）。保存后草稿要重新测试才能发布 */
import { dictOptions, dictLabel, type DictType } from '@boardgame/labels'
import { useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Button, Dialog, Input, MessagePlugin, Select, Space, Textarea, Typography } from 'tdesign-react'
import { api, errorText, unwrap, type Schemas } from '../../api'
import { useT } from '../../i18n'
import { useKbWrite, type Kb } from './RuleLibrary'
import { isWhole, sectionName } from './kbView'
import { hasTable, spellTable } from './tableText'

type Patch = Schemas['KbPatchOut']
type TestIn = Schemas['TestIn']
type Question = Kb['questions'][number]

const pathOf = (kb: Kb) => ({ params: { path: { kb_id: kb.id } } })

function Form(props: { title: string; busy: boolean; ok: boolean; onSave: () => void; onClose: () => void; children: ReactNode; width?: number }) {
  const { t } = useT()
  return (
    <Dialog
      visible
      width={props.width ?? 640}
      header={props.title}
      confirmBtn={{ content: t('保存'), loading: props.busy, disabled: !props.ok }}
      onConfirm={props.onSave}
      onClose={props.onClose}
    >
      <Space direction='vertical' style={{ width: '100%' }}>
        {props.children}
      </Space>
    </Dialog>
  )
}

const Field = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className='kb-field'>
    <Typography.Text theme='secondary'>{label}</Typography.Text>
    {children}
  </div>
)

/** 选依据：小节或段落，需要时加上补丁卡 */
function RefPicker({ kb, value, onChange, patches = true, max = 5 }: { kb: Kb; value: string[]; onChange: (v: string[]) => void; patches?: boolean; max?: number }) {
  const options = [
    ...kb.sections.map((s) => ({ value: s.code, label: `${s.code} ${sectionName(s)}` })),
    ...(patches ? kb.patches.map((p) => ({ value: p.code, label: `${p.code} ${p.text.slice(0, 24)}` })) : [])
  ]
  return <Select multiple filterable max={max} options={options} value={value} onChange={(v) => onChange(v as string[])} />
}

const KindPicker = <K extends string>({ type, value, onChange, hide }: { type: DictType; value: K; onChange: (v: K) => void; hide?: K }) => (
  <Select value={value} options={dictOptions(type, value).filter((o) => o.value !== hide).map((o) => ({ value: o.value, label: dictLabel(type, o.value) }))} onChange={(v) => onChange(v as K)} />
)

/** 竖线表格转成每格带表头的写法，由程序转，不经过模型 */
function SpellTable({ text, onChange }: { text: string; onChange: (v: string) => void }) {
  const { t } = useT()
  if (!hasTable(text)) return null
  return (
    <Space align='center' breakLine>
      <Button size='small' variant='outline' onClick={() => onChange(spellTable(text))}>
        {t('每格带上表头')}
      </Button>
      <Typography.Text theme='secondary'>{t('竖线表格容易被看错列。数字核对好、表头合并成一行后点这里，保存前再看一遍。')}</Typography.Text>
    </Space>
  )
}

export function SectionDialog({ kb, section, onClose }: { kb: Kb; section: Kb['sections'][number]; onClose: () => void }) {
  const { t } = useT()
  const [title, setTitle] = useState(section.title)
  const [text, setText] = useState(section.text)
  const save = useKbWrite(
    kb.id,
    () => unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/sections/{code}', { params: { path: { kb_id: kb.id, code: section.code } }, body: { title, text } })),
    onClose
  )
  return (
    <Form title={t('修改 {{code}}', { code: section.code })} busy={save.isPending} ok={(isWhole(kb) || !!title.trim()) && !!text.trim()} onSave={() => save.mutate(undefined)} onClose={onClose} width={760}>
      <Field label={isWhole(kb) ? t('标题（可不填）') : t('标题')}>
        <Input value={title} maxlength={128} onChange={setTitle} />
      </Field>
      <Field label={t('原文（只改识别错的字，不要改写规则）')}>
        <Textarea value={text} maxlength={8000} autosize={{ minRows: 8, maxRows: 20 }} onChange={setText} />
        <SpellTable text={text} onChange={setText} />
      </Field>
    </Form>
  )
}

/** 把没读到的图表补录成小节：截图和识别草稿放在一起对照 */
export function FigureDialog({ kb, figure, image, onClose }: { kb: Kb; figure: Kb['figures'][number]; image: ReactNode; onClose: () => void }) {
  const { t } = useT()
  const [title, setTitle] = useState('')
  const [text, setText] = useState(figure.text)
  const save = useKbWrite(
    kb.id,
    () => unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/figures/{figure_id}', { params: { path: { kb_id: kb.id, figure_id: figure.id } }, body: { title, text } })),
    onClose
  )
  return (
    <Form title={t('补录图表')} busy={save.isPending} ok={!!title.trim() && !!text.trim()} onSave={() => save.mutate(undefined)} onClose={onClose} width={860}>
      {image}
      <Field label={t('标题')}>
        <Input value={title} maxlength={128} onChange={setTitle} />
      </Field>
      <Field label={t('内容（下面是识别草稿，数字常会错行，请逐格对照截图）')}>
        <Textarea value={text} maxlength={8000} autosize={{ minRows: 8, maxRows: 20 }} onChange={setText} />
        <SpellTable text={text} onChange={setText} />
      </Field>
    </Form>
  )
}

export function PatchDialog({ kb, patch, kind = 'PITFALL', onClose }: { kb: Kb; patch?: Patch; kind?: Patch['kind']; onClose: () => void }) {
  const { t } = useT()
  const [f, setF] = useState<Schemas['PatchEdit']>({ kind: patch?.kind ?? kind, text: patch?.text ?? '', basis: patch?.basis ?? '', sections: patch?.sections ?? [] })
  const save = useKbWrite(
    kb.id,
    () =>
      patch
        ? unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/patches/{code}', { params: { path: { kb_id: kb.id, code: patch.code } }, body: f }))
        : unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/patches', { ...pathOf(kb), body: f })),
    onClose
  )
  const ok = !!f.text.trim() && !!f.basis.trim() && f.sections.length > 0
  return (
    <Form title={patch ? t('修改 {{code}}', { code: patch.code }) : t('加一条')} busy={save.isPending} ok={ok} onSave={() => save.mutate(undefined)} onClose={onClose}>
      <Field label={t('种类')}>
        <KindPicker type='rul.patch_kind' value={f.kind} hide={isWhole(kb) ? undefined : 'HOUSE'} onChange={(kind) => setF({ ...f, kind })} />
      </Field>
      <Field label={t('内容')}>
        <Textarea value={f.text} maxlength={1000} autosize={{ minRows: 3, maxRows: 10 }} onChange={(text) => setF({ ...f, text })} />
      </Field>
      <Field label={t('依据，例如 规则书第 5 页')}>
        <Input value={f.basis} maxlength={128} onChange={(basis) => setF({ ...f, basis })} />
      </Field>
      <Field label={t('说明的是哪几段规则')}>
        <RefPicker kb={kb} patches={false} value={f.sections} onChange={(sections) => setF({ ...f, sections })} />
      </Field>
      <Typography.Text theme='secondary'>{t('保存就表示您已核对过。')}</Typography.Text>
    </Form>
  )
}

/** 加测试题；从反馈加入时带上原来的问题，没有草稿会自动从线上版复制一份 */
export function TestDialog({ kb, feedback, onClose, onAdded }: { kb: Kb; feedback?: Schemas['FeedbackRow']; onClose: () => void; onAdded?: (kbId: string) => void }) {
  const { t } = useT()
  const qc = useQueryClient()
  const [f, setF] = useState<TestIn>({ kind: feedback ? 'PITFALL' : 'NORMAL', question: feedback?.question ?? '', expect: '', refs: [] })
  const [busy, setBusy] = useState(false)
  const refs = f.refs ?? []
  const save = async () => {
    setBusy(true)
    const body = { ...f, refs: f.kind === 'NONE' ? [] : refs }
    try {
      if (feedback) {
        const r = await unwrap(api.POST('/api/v1/rul/feedback/{message_id}', { params: { path: { message_id: feedback.id } }, body: { test: body } }))
        void qc.invalidateQueries({ queryKey: ['rul-feedback'] })
        if (r.kb_id) {
          void qc.invalidateQueries({ queryKey: ['rul-kb', r.kb_id] })
          onAdded?.(r.kb_id)
        }
      } else {
        qc.setQueryData(['rul-kb', kb.id], await unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/tests', { ...pathOf(kb), body })))
      }
      void qc.invalidateQueries({ queryKey: ['rul-kbs'] })
      onClose()
    } catch (e) {
      MessagePlugin.error(errorText(e))
      setBusy(false)
    }
  }
  const ok = !!f.question.trim() && !!f.expect.trim() && (f.kind === 'NONE' || refs.length > 0)
  return (
    <Form title={t('加测试题')} busy={busy} ok={ok} onSave={() => void save()} onClose={onClose}>
      <Field label={t('种类')}>
        <KindPicker type='rul.test_kind' value={f.kind} onChange={(kind) => setF({ ...f, kind })} />
      </Field>
      <Field label={t('问题')}>
        <Input value={f.question} maxlength={200} onChange={(question) => setF({ ...f, question })} />
      </Field>
      <Field label={f.kind === 'NONE' ? t('规则里没有写到什么') : t('标准答案')}>
        <Textarea value={f.expect} maxlength={500} autosize={{ minRows: 2, maxRows: 6 }} onChange={(expect) => setF({ ...f, expect })} />
      </Field>
      {f.kind !== 'NONE' && (
        <Field label={t('答案在哪几段规则')}>
          <RefPicker kb={kb} value={refs} onChange={(v) => setF({ ...f, refs: v })} />
        </Field>
      )}
      <Typography.Text theme='secondary'>{feedback && kb.status !== 'DRAFT' ? t('会从线上版复制一份草稿，再把题加进去。') : t('加题后要重新测试。')}</Typography.Text>
    </Form>
  )
}

export function LessonDialog({ kb, step, onClose }: { kb: Kb; step?: Schemas['KbLessonOut']; onClose: () => void }) {
  const { t } = useT()
  const [f, setF] = useState<Schemas['LessonEdit']>({ kind: step?.kind ?? kb.lesson_missing[0] ?? 'ACTION', title: step?.title ?? '', text: step?.text ?? '', refs: step?.refs ?? [] })
  const save = useKbWrite(
    kb.id,
    () =>
      step
        ? unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/lesson/{step_id}', { params: { path: { kb_id: kb.id, step_id: step.id } }, body: f }))
        : unwrap(api.POST('/api/v1/rul/kbs/{kb_id}/lesson', { ...pathOf(kb), body: f })),
    onClose
  )
  return (
    <Form title={step ? t('修改讲稿') : t('加一段讲稿')} busy={save.isPending} ok={!!f.title.trim() && !!f.text.trim() && f.refs.length > 0} onSave={() => save.mutate(undefined)} onClose={onClose}>
      <Field label={t('种类')}>
        <KindPicker type='rul.lesson_part' value={f.kind} onChange={(kind) => setF({ ...f, kind })} />
      </Field>
      <Field label={t('标题')}>
        <Input value={f.title} maxlength={30} onChange={(title) => setF({ ...f, title })} />
      </Field>
      <Field label={t('内容')}>
        <Textarea value={f.text} maxlength={400} autosize={{ minRows: 5, maxRows: 12 }} onChange={(text) => setF({ ...f, text })} />
      </Field>
      <Field label={t('依据')}>
        <RefPicker kb={kb} max={10} value={f.refs} onChange={(refs) => setF({ ...f, refs })} />
      </Field>
      <Typography.Text theme='secondary'>{t('保存就表示您已核对过。')}</Typography.Text>
    </Form>
  )
}

export function SynonymsDialog({ kb, onClose }: { kb: Kb; onClose: () => void }) {
  const { t } = useT()
  const [rows, setRows] = useState(kb.synonyms.map((s) => ({ names: s.aliases.join('、'), term: s.term })))
  const set = (i: number, p: Partial<(typeof rows)[number]>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...p } : r)))
  const names = (s: string) => s.split(/[、,，]/).map((x) => x.trim()).filter(Boolean)
  const save = useKbWrite(
    kb.id,
    () => unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/synonyms', { ...pathOf(kb), body: { synonyms: rows.map((r) => ({ aliases: names(r.names), term: r.term.trim() })) } })),
    onClose
  )
  return (
    <Form title={t('顾客的叫法')} busy={save.isPending} ok={rows.every((r) => names(r.names).length > 0 && !!r.term.trim())} onSave={() => save.mutate(undefined)} onClose={onClose} width={720}>
      {rows.map((r, i) => (
        <div key={i} className='kb-row'>
          <Input value={r.names} placeholder={t('叫法，几个用顿号隔开')} onChange={(v) => set(i, { names: v })} />
          <span>→</span>
          <Input value={r.term} maxlength={64} placeholder={t('规则书里的说法')} onChange={(v) => set(i, { term: v })} />
          <Button variant='text' theme='danger' onClick={() => setRows(rows.filter((_, j) => j !== i))}>
            {t('删除')}
          </Button>
        </div>
      ))}
      <Button variant='outline' onClick={() => setRows([...rows, { names: '', term: '' }])}>
        {t('加一行')}
      </Button>
    </Form>
  )
}

export function QuestionsDialog({ kb, onClose }: { kb: Kb; onClose: () => void }) {
  const { t } = useT()
  const [rows, setRows] = useState<Question[]>(kb.questions)
  const set = (i: number, p: Partial<Question>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...p } : r)))
  const save = useKbWrite(kb.id, () => unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/questions', { ...pathOf(kb), body: { questions: rows } })), onClose)
  return (
    <Form title={t('常问问题')} busy={save.isPending} ok={rows.every((r) => !!r.text.trim() && r.refs.length > 0)} onSave={() => save.mutate(undefined)} onClose={onClose} width={820}>
      {rows.map((r, i) => (
        <div key={i} className='kb-row'>
          <Input value={r.text} maxlength={40} placeholder={t('问题')} onChange={(v) => set(i, { text: v })} />
          <RefPicker kb={kb} value={r.refs} onChange={(refs) => set(i, { refs })} />
          <Button variant='text' theme='danger' onClick={() => setRows(rows.filter((_, j) => j !== i))}>
            {t('删除')}
          </Button>
        </div>
      ))}
      <Button variant='outline' onClick={() => setRows([...rows, { text: '', kind: 'NORMAL', refs: [] }])}>
        {t('加一行')}
      </Button>
    </Form>
  )
}
