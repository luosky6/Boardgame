import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import {
  Button,
  Checkbox,
  DatePicker,
  Dialog,
  Drawer,
  Input,
  InputNumber,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Textarea,
  MessagePlugin,
  Typography
} from 'tdesign-react'
import { Detail, DetailHead, Empty, InfoGrid, Pill, Section } from '../../components/Detail'
import { api, errorText, unwrap, type Schemas } from '../../api'
import { useT } from '../../i18n'
import { useWrite } from '../common'
import './arrival.css'
import { players, useAllTitles, useTerms, useTitle, categoryNames, type TitleBrief, type TitleDetail } from './shared'
import { dictLabel, dictOptions } from '@boardgame/labels'

type Kind = TitleBrief['kind']
type Arrival = NonNullable<TitleBrief['arrival_status']>
type ShipPrecision = 'NONE' | 'MONTH' | 'DAY'
type RelationKind = Schemas['RelationOut']['kind']

interface TitleForm {
  id?: string
  version?: number
  kind: Kind
  base_title_id?: string
  code: string
  name: string
  aliases: string
  difficulty: number
  min_players: number
  max_players: number
  best_players: string
  skip_players: string
  duration_min: number
  cover_url: string
  rules_summary: string
  tutorial_links: string
  listed: boolean
  term_ids: string[]
  arrival_status: Arrival
  ship_precision: ShipPrecision
  ship_on: string
  arrived_on: string
}

const EMPTY: TitleForm = {
  kind: 'BASE',
  code: '',
  name: '',
  aliases: '',
  difficulty: 2,
  min_players: 2,
  max_players: 4,
  best_players: '',
  skip_players: '',
  duration_min: 60,
  cover_url: '',
  rules_summary: '',
  tutorial_links: '',
  listed: true,
  term_ids: [],
  arrival_status: 'ARRIVED',
  ship_precision: 'NONE',
  ship_on: '',
  arrived_on: ''
}

const DEFAULT_LANGUAGE = '中文' // i18n-exempt 版本语言是业务数据，库里存中文语言名

const fromDetail = (t: TitleDetail): TitleForm => ({
  id: t.id,
  version: t.version,
  kind: t.kind,
  base_title_id: t.base_title_id ?? undefined,
  code: t.code,
  name: t.name,
  aliases: t.aliases.join('，'),
  difficulty: t.difficulty,
  min_players: t.min_players,
  max_players: t.max_players,
  best_players: t.best_players.join('，'),
  skip_players: t.skip_players.join('，'),
  duration_min: t.duration_min,
  cover_url: t.cover_url ?? '',
  rules_summary: t.rules_summary ?? '',
  tutorial_links: t.tutorial_links.map((l) => `${l.title} | ${l.url}`).join('\n'),
  listed: t.listed,
  term_ids: t.term_ids,
  arrival_status: t.arrival_status ?? 'ARRIVED',
  ship_precision: t.ship_precision ?? 'NONE',
  ship_on: t.ship_on ?? '',
  arrived_on: t.arrived_on ?? ''
})

const counts = (s: string) => s.split(/[,，、\s]+/).filter(Boolean).map(Number)

function body(f: TitleForm) {
  return {
    name: f.name,
    aliases: f.aliases.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
    difficulty: f.difficulty,
    min_players: f.min_players,
    max_players: f.max_players,
    best_players: counts(f.best_players),
    skip_players: counts(f.skip_players),
    duration_min: f.duration_min,
    cover_url: f.cover_url.trim() || null,
    rules_summary: f.rules_summary.trim() || null,
    tutorial_links: f.tutorial_links
      .split('\n')
      .map((line) => line.split('|').map((s) => s.trim()))
      .filter(([t, u]) => t && u)
      .map(([title, url]) => ({ title, url })),
    listed: f.listed,
    term_ids: f.term_ids,
    arrival_status: f.arrival_status,
    ship_on: f.arrival_status === 'CROWDFUNDING' && f.ship_precision !== 'NONE' && f.ship_on ? f.ship_on : null,
    ship_precision: f.arrival_status === 'CROWDFUNDING' && f.ship_precision !== 'NONE' && f.ship_on ? f.ship_precision : null,
    arrived_on: f.arrival_status === 'ARRIVED' && f.arrived_on ? f.arrived_on : null
  }
}

/** 作品列表：搜索、新建 / 编辑（含扩展归属、词表），详情抽屉里维护版本和版本关系 */
export function Titles() {
  const { t } = useT()
  const { data: terms = [] } = useTerms()
  const [q, setQ] = useState('')
  const { data = [], isLoading } = useAllTitles()
  const [edit, setEdit] = useState<TitleForm>()
  const [openId, setOpenId] = useState<string>()
  const keyword = q.trim().toLowerCase()
  const rows = keyword ? data.filter((it) => it.name.toLowerCase().includes(keyword) || it.code.toLowerCase().includes(keyword)) : data

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space>
        <Input placeholder={t('按名称或编号过滤')} value={q} onChange={(v) => setQ(String(v))} clearable style={{ width: 260 }} />
        <Button onClick={() => setEdit({ ...EMPTY })}>{t('新增作品')}</Button>
      </Space>
      <Table
        rowKey='id'
        loading={isLoading}
        data={[...rows].sort((a, b) => a.code.localeCompare(b.code))}
        pagination={{ defaultPageSize: 20 }}
        columns={[
          { colKey: 'code', title: t('编号'), width: 120 },
          {
            colKey: 'name',
            title: t('名称'),
            cell: ({ row }: { row: TitleBrief }) => (
              <Space size={4}>
                {row.name}
                {row.kind === 'EXPANSION' && <Tag size='small'>{t('扩展')}</Tag>}
                {!row.in_store && <Tag size='small'>{t('只在资料库')}</Tag>}
                {row.in_store && !row.listed && <Tag size='small' theme='warning'>{t('未上架')}</Tag>}
                {row.arrival_status && row.arrival_status !== 'ARRIVED' && (
                  <Tag size='small' theme={row.arrival_status === 'CROWDFUNDING' ? 'warning' : 'primary'} variant='light'>
                    {dictLabel('gam.arrival_status', row.arrival_status)}
                  </Tag>
                )}
              </Space>
            )
          },
          { colKey: 'players', title: t('人数'), width: 80, cell: ({ row }: { row: TitleBrief }) => players(row) },
          { colKey: 'duration_min', title: t('时长'), width: 80 },
          { colKey: 'difficulty', title: t('难度'), width: 70 },
          { colKey: 'category_ids', title: t('分类'), cell: ({ row }: { row: TitleBrief }) => categoryNames(terms, row.category_ids) },
          { colKey: 'mechanics', title: t('机制'), cell: ({ row }: { row: TitleBrief }) => row.mechanics.join(t('、')) },
          { colKey: 'available_count', title: t('在架'), width: 70 },
          {
            colKey: 'op',
            title: t('操作'),
            width: 100,
            cell: ({ row }: { row: TitleBrief }) => (
              <Button variant='text' onClick={() => setOpenId(row.id)}>
                {t('详情')}
              </Button>
            )
          }
        ]}
      />
      {edit && <TitleDialog form={edit} onClose={() => setEdit(undefined)} />}
      <Drawer className='detail-drawer' visible={!!openId} size='720px' header={t('作品详情')} footer={false} onClose={() => setOpenId(undefined)}>
        {openId && <TitlePanel id={openId} onEdit={(d) => setEdit(fromDetail(d))} onOpen={setOpenId} />}
      </Drawer>
    </Space>
  )
}

function TitleDialog({ form: initial, onClose }: { form: TitleForm; onClose: () => void }) {
  const { t } = useT()
  const [f, setF] = useState(initial)
  const { data: titles = [] } = useAllTitles()
  const { data: terms = [] } = useTerms()
  const set = (p: Partial<TitleForm>) => setF({ ...f, ...p })
  const save = useWrite(
    (x: TitleForm) =>
      unwrap(
        x.id
          ? api.PUT('/api/v1/gam/titles/{title_id}', { params: { path: { title_id: x.id } }, body: { ...body(x), version: x.version! } })
          : api.POST('/api/v1/gam/titles', {
              body: { ...body(x), kind: x.kind, base_title_id: x.kind === 'EXPANSION' ? x.base_title_id ?? null : null, code: x.code.trim() || null }
            })
      ),
    [['gam']]
  )
  // 已停用的词只在已经选中时显示（可以保留，不能新选）
  const termOptions = (kind: Schemas['TermOut']['kind']) =>
    terms.filter((it) => it.kind === kind && (it.active || f.term_ids.includes(it.id))).map((it) => ({ label: it.active ? it.name : `${it.name}${t('（已停用）')}`, value: it.id }))
  const pick = (kind: Schemas['TermOut']['kind'], ids: string[]) => {
    const other = f.term_ids.filter((id) => terms.find((it) => it.id === id)?.kind !== kind)
    set({ term_ids: [...other, ...ids] })
  }
  const kindOf = (id: string) => terms.find((it) => it.id === id)?.kind
  // 分类（S54）：选细分时带上所属大类；去掉大类时它的细分也去掉
  const parentOf = (id: string) => terms.find((it) => it.id === id)?.parent_id
  const pickCategory = (ids: string[]) =>
    set({ term_ids: [...f.term_ids.filter((id) => !['CATEGORY', 'SUBCATEGORY'].includes(kindOf(id) ?? '')), ...ids, ...chosen('SUBCATEGORY').filter((id) => ids.includes(parentOf(id) ?? ''))] })
  const pickSub = (ids: string[]) => {
    const others = f.term_ids.filter((id) => kindOf(id) !== 'SUBCATEGORY')
    set({ term_ids: [...new Set([...others, ...ids, ...ids.flatMap((id) => parentOf(id) ?? [])])] })
  }
  // 所属大类停用的细分不能新选
  const usable = (id: string) => f.term_ids.includes(id) || terms.find((it) => it.id === parentOf(id))?.active
  const subOptions = termOptions('SUBCATEGORY').filter((o) => usable(o.value)).map((o) => ({ ...o, label: `${terms.find((it) => it.id === parentOf(o.value))?.name ?? ''} / ${o.label}` }))
  // 从集石链接填表（GAM-17）：只覆盖集石有的字段，店长确认后照常保存
  const [link, setLink] = useState('')
  const [draft, setDraft] = useState<Schemas['TitleDraft']>()
  const [looking, setLooking] = useState(false)
  const lookup = async () => {
    setLooking(true)
    try {
      const d = await unwrap(api.POST('/api/v1/gam/titles/draft-from-gstone', { body: { link } }))
      setDraft(d)
      const kept = f.term_ids.filter((id) => !['MECHANIC', 'STAFF_TAG'].includes(kindOf(id) ?? ''))
      const classified = kept.some((id) => kindOf(id) === 'CATEGORY')
      setF({
        ...f,
        name: d.name,
        aliases: d.aliases.join('，'),
        min_players: d.min_players,
        max_players: d.max_players,
        best_players: d.best_players.join('，'),
        skip_players: d.skip_players.join('，'),
        duration_min: d.duration_min,
        difficulty: d.difficulty,
        cover_url: d.cover_url ?? f.cover_url,
        rules_summary: d.rules_summary ?? f.rules_summary,
        // 机制和推荐标签换成集石对上的；分类只在还没选过时用集石带出的大类
        term_ids: [...kept, ...d.term_ids.filter((id) => !classified || kindOf(id) !== 'CATEGORY')]
      })
      MessagePlugin.success(t('已按集石填好，请核对后保存'))
    } catch (e) {
      MessagePlugin.error(errorText(e))
    } finally {
      setLooking(false)
    }
  }
  // 没对上的集石机制：选好本店机制后保存对照（以后自动对上），并加到当前草稿（S28d）
  const mapMode = useWrite(
    (x: { alias: string; term_id: string }) => unwrap(api.POST('/api/v1/gam/mechanic-aliases', { body: x })),
    [['gam', 'aliases']],
    t('已保存对照')
  )
  const onMap = (alias: string, term_id: string) =>
    mapMode.mutate(
      { alias, term_id },
      {
        onSuccess: () => {
          setDraft((d) => d && { ...d, unmatched_modes: d.unmatched_modes.filter((m) => m !== alias) })
          setF((x) => (x.term_ids.includes(term_id) ? x : { ...x, term_ids: [...x.term_ids, term_id] }))
        }
      }
    )
  const chosen = (kind: Schemas['TermOut']['kind']) => f.term_ids.filter((id) => terms.find((it) => it.id === id)?.kind === kind)

  return (
    <Dialog
      visible
      width={640}
      className='m05-dialog'
      header={
        <span className='m05-dialog__title'>
          <span>{f.id ? t('编辑作品 · {{code}} {{name}}', { code: f.code, name: initial.name }) : t('新增作品')}</span>
          <span className='m05-dialog__crumb'>{t('桌游')} › {t('作品')}</span>
        </span>
      }
      confirmBtn={t('保存')}
      cancelBtn={{ content: t('取消'), variant: 'outline' }}
      onClose={onClose}
      confirmLoading={save.isPending}
      onConfirm={() => save.mutate(f, { onSuccess: onClose })}
    >
      <Space direction='vertical' style={{ width: '100%' }}>
        {!f.id && (
          <Space align='center'>
            <Select
              label={t('类型：')}
              value={f.kind}
              style={{ width: 200 }}
              options={[
                { label: t('基础作品'), value: 'BASE' },
                { label: t('扩展'), value: 'EXPANSION' }
              ]}
              onChange={(v) => set({ kind: v as Kind })}
            />
            {f.kind === 'EXPANSION' && (
              <Select
                label={t('所属基础作品：')}
                filterable
                style={{ width: 300 }}
                value={f.base_title_id}
                options={titles.filter((it) => it.kind === 'BASE').map((it) => ({ label: `${it.code} ${it.name}`, value: it.id }))}
                onChange={(v) => set({ base_title_id: String(v) })}
              />
            )}
          </Space>
        )}
        {!f.id && (
          <div className='gstone-lookup'>
            <Input label={t('集石链接：')} placeholder={t('粘贴集石作品页链接，如 gstonegames.com/game/info-12345.html')} value={link} onChange={(v) => setLink(String(v))} onEnter={() => link.trim() && lookup()} />
            <Button variant='outline' loading={looking} disabled={!link.trim()} onClick={lookup}>
              {t('从集石填写')}
            </Button>
          </div>
        )}
        {draft && (
          <Typography.Text theme='secondary' className='gstone-lookup__note'>
            {t('来源：')}
            <a href={draft.source_url} target='_blank' rel='noreferrer'>
              {t('集石作品页')}
            </a>
            {draft.publisher && ` · ${t('出版社 {{name}}（记在版本上）', { name: draft.publisher })}`}
          </Typography.Text>
        )}
        {draft?.unmatched_modes.map((m) => (
          <Space key={m} align='center' size='small'>
            <Typography.Text>{t('集石的「{{name}}」还没有对应的机制', { name: m })}</Typography.Text>
            <Select
              size='small'
              filterable
              style={{ width: 180 }}
              placeholder={t('对应到…')}
              value=''
              disabled={mapMode.isPending}
              options={terms.filter((it) => it.kind === 'MECHANIC' && it.active).map((it) => ({ label: it.name, value: it.id }))}
              onChange={(v) => v && onMap(m, String(v))}
            />
          </Space>
        ))}
        {!f.id && <Input label={t('编号：')} placeholder={t('留空自动分配')} value={f.code} onChange={(v) => set({ code: String(v) })} />}
        <Input label={t('名称：')} maxlength={64} value={f.name} onChange={(v) => set({ name: String(v) })} />
        <Input label={t('别名：')} placeholder={t('多个用逗号分隔，用于搜索')} value={f.aliases} onChange={(v) => set({ aliases: String(v) })} />
        <Space>
          <InputNumber label={t('人数：')} min={1} max={99} value={f.min_players} onChange={(v) => set({ min_players: Number(v) })} />
          <InputNumber label={t('至')} min={1} max={99} value={f.max_players} onChange={(v) => set({ max_players: Number(v) })} />
        </Space>
        <Space>
          <Input label={t('最佳人数：')} placeholder={t('例如 3，4')} value={f.best_players} onChange={(v) => set({ best_players: String(v) })} />
          <Input label={t('中间不支持的人数：')} placeholder={t('没有就留空')} value={f.skip_players} onChange={(v) => set({ skip_players: String(v) })} />
        </Space>
        <Space>
          <InputNumber label={t('时长（分钟）：')} min={1} max={1440} value={f.duration_min} onChange={(v) => set({ duration_min: Number(v) })} />
          <InputNumber label={t('难度（1~5）：')} min={1} max={5} value={f.difficulty} onChange={(v) => set({ difficulty: Number(v) })} />
        </Space>
        <Select label={t('大类：')} multiple filterable value={chosen('CATEGORY')} options={termOptions('CATEGORY')} onChange={(v) => pickCategory(v as string[])} />
        <Select label={t('细分：')} multiple filterable value={chosen('SUBCATEGORY')} options={subOptions} onChange={(v) => pickSub(v as string[])} />
        <Select label={t('机制：')} multiple filterable value={chosen('MECHANIC')} options={termOptions('MECHANIC')} onChange={(v) => pick('MECHANIC', v as string[])} />
        <Select label={t('推荐标签：')} multiple filterable value={chosen('STAFF_TAG')} options={termOptions('STAFF_TAG')} onChange={(v) => pick('STAFF_TAG', v as string[])} />
        <Input label={t('封面图链接：')} value={f.cover_url} onChange={(v) => set({ cover_url: String(v) })} />
        {f.cover_url.trim() && <img className='gstone-lookup__cover' src={f.cover_url.trim()} alt={t('封面预览')} />}
        <Typography.Text>{t('规则简介')}</Typography.Text>
        <Textarea maxlength={2000} autosize={{ minRows: 3 }} value={f.rules_summary} onChange={(v) => set({ rules_summary: String(v) })} />
        <Typography.Text>{t('教学链接（每行一个：标题 | 链接）')}</Typography.Text>
        <Textarea autosize={{ minRows: 2 }} value={f.tutorial_links} onChange={(v) => set({ tutorial_links: String(v) })} />
        <Checkbox checked={f.listed} onChange={(v) => set({ listed: !!v })}>
          {t('在顾客端上架')}
        </Checkbox>
        <ArrivalFields f={f} set={set} />
      </Space>
    </Dialog>
  )
}

/** 到店状态（S16 spec §2，定稿 AdminArrival）：众筹中可填预计发货（到月或到日，日期清空等于不填）；到店日期可改可清空 */
function ArrivalFields({ f, set }: { f: TitleForm; set: (p: Partial<TitleForm>) => void }) {
  const { t } = useT()
  const { data: showcase } = useQuery({ queryKey: ['showcase-settings'], queryFn: () => unwrap(api.GET('/api/v1/gam/showcase-settings')) })
  // 日期精度只有到月 / 到日；日期为空时存"不填"，精度只记在界面上
  const [mode, setMode] = useState<'MONTH' | 'DAY'>(f.ship_precision === 'MONTH' ? 'MONTH' : 'DAY')
  const pickMode = (m: 'MONTH' | 'DAY') => {
    setMode(m)
    if (!f.ship_on) return
    set({ ship_precision: m, ship_on: m === 'MONTH' ? `${f.ship_on.slice(0, 7)}-01` : f.ship_on })
  }
  const newDays = showcase?.new_days ?? 30
  return (
    <div className='m05-arrival'>
      <h2 className='m05-arrival__title'>{t('到店状态')}</h2>
      <div className='m05-arrival__grid'>
        <span className='m05-arrival__label'>{t('状态')}</span>
        <div role='radiogroup' aria-label={t('到店状态')} className='m05-arrival__modes'>
          {dictOptions<Arrival>('gam.arrival_status').map(({ value: k, label }) => (
            <button
              key={k}
              type='button'
              role='radio'
              aria-checked={f.arrival_status === k}
              className={`m05-arrival__mode${f.arrival_status === k ? ' is-on' : ''}`}
              onClick={() => set({ arrival_status: k })}
            >
              {label}
            </button>
          ))}
        </div>

        {f.arrival_status === 'CROWDFUNDING' && (
          <>
            <span className='m05-arrival__label'>{t('预计发货')}</span>
            <div className='m05-arrival__line'>
              <div role='radiogroup' aria-label={t('日期精度')} className='m05-arrival__seg'>
                {(['MONTH', 'DAY'] as const).map((m) => (
                  <button key={m} type='button' role='radio' aria-checked={mode === m} className={mode === m ? 'is-on' : ''} onClick={() => pickMode(m)}>
                    {m === 'MONTH' ? t('到月') : t('到日')}
                  </button>
                ))}
              </div>
              <DatePicker
                style={{ width: 140 }}
                clearable
                mode={mode === 'MONTH' ? 'month' : 'date'}
                format={mode === 'MONTH' ? t('YYYY 年 M 月') : 'YYYY-MM-DD'}
                valueType='YYYY-MM-DD'
                value={f.ship_on}
                onChange={(v) => {
                  const on = v ? String(v) : ''
                  set({ ship_on: on, ship_precision: on ? mode : 'NONE' })
                }}
              />
              <span className='m05-arrival__hint'>{t('可不填')}</span>
            </div>
            <span />
            <span className='m05-arrival__note'>
              {t('有具体日期显示“预计 2027 年 3 月 15 日发货”；只知道月份选“到月”，显示“预计 2027 年 3 月发货”；不填只显示“众筹中”。')}
            </span>
          </>
        )}

        <span className='m05-arrival__label'>{t('到店日期')}</span>
        <div className='m05-arrival__line'>
          <DatePicker style={{ width: 140 }} valueType='YYYY-MM-DD' value={f.arrived_on} clearable onChange={(v) => set({ arrived_on: String(v ?? '') })} />
          <span className='m05-arrival__muted'>{t('登记第一盒库存时自动记为当天，并自动改为“已到店”；也可以手动改')}</span>
        </div>
      </div>
      <div className='m05-arrival__box'>
        <span>· {t('众筹中、在路上的作品不出现在“全部桌游”列表，只在“即将到店”里显示，顾客可以加入想玩。')}</span>
        <span>· {t('到店日期在最近 {{days}} 天内的作品显示在“最新到店”（天数在 M-06 规则里可改）。', { days: newDays })}</span>
        <span>· {t('批量导入的旧库存不算新到，不填到店日期。')}</span>
      </div>
    </div>
  )
}

interface EditionForm {
  id?: string
  version?: number
  name: string
  language: string
  publisher: string
  code: string
}

function TitlePanel({ id, onEdit, onOpen }: { id: string; onEdit: (t: TitleDetail) => void; onOpen: (id: string) => void }) {
  const { data: ti } = useTitle(id)
  const { data: terms = [] } = useTerms()
  const { t } = useT()
  const [ed, setEd] = useState<EditionForm>()
  const [rel, setRel] = useState<{ from?: string; kind: RelationKind; titleId?: string; to?: string }>()
  const { data: titles = [] } = useAllTitles()
  const { data: target } = useTitle(rel?.titleId)
  const saveEd = useWrite(
    (e: EditionForm) => {
      const common = { name: e.name, language: e.language, publisher: e.publisher.trim() || null }
      return unwrap(
        e.id
          ? api.PUT('/api/v1/gam/editions/{edition_id}', { params: { path: { edition_id: e.id } }, body: { ...common, version: e.version! } })
          : api.POST('/api/v1/gam/editions', { body: { ...common, title_id: id, code: e.code.trim() || null } })
      )
    },
    [['gam']]
  )
  const addRel = useWrite(
    (r: NonNullable<typeof rel>) => unwrap(api.POST('/api/v1/gam/edition-relations', { body: { from_edition_id: r.from!, to_edition_id: r.to!, kind: r.kind } })),
    [['gam']]
  )
  const delRel = useWrite(
    (rid: string) => unwrap(api.DELETE('/api/v1/gam/edition-relations/{relation_id}', { params: { path: { relation_id: rid } } })),
    [['gam']],
    t('已删除')
  )
  if (!ti) return null
  const arrival = ti.arrival_status ?? 'ARRIVED'
  const arrivalText =
    arrival === 'ARRIVED'
      ? ti.arrived_on
        ? t('{{date}} 到店', { date: ti.arrived_on })
        : t('已到店')
      : `${dictLabel('gam.arrival_status', arrival)}${ti.ship_on ? ` · ${t('预计 {{date}} 发货', { date: ti.ship_precision === 'MONTH' ? ti.ship_on.slice(0, 7) : ti.ship_on })}` : ''}`
  return (
    <Detail>
      <DetailHead
        cover={ti.cover_url ?? null}
        coverText={ti.name.slice(0, 1)}
        code={ti.code}
        title={ti.name}
        status={<Pill tone={arrival === 'ARRIVED' ? 'green' : arrival === 'IN_TRANSIT' ? 'blue' : 'orange'}>{dictLabel('gam.arrival_status', arrival)}</Pill>}
        sub={arrivalText}
        actions={
          <Button variant='outline' onClick={() => onEdit(ti)}>
            {t('编辑')}
          </Button>
        }
        stats={[
          { label: t('人数'), value: t('{{players}} 人', { players: players(ti) }) },
          { label: t('时长'), value: t('{{n}} 分钟', { n: ti.duration_min }) },
          { label: t('难度'), value: ti.difficulty },
          { label: t('在架'), value: t('{{count}} 盒', { count: ti.available_count }) },
          { label: t('评分'), value: ti.rating?.count ? (ti.rating.avg ?? t('人数不足')) : '—' }
        ]}
      />

      <Section title={t('基本信息')}>
        <InfoGrid
          items={[
            [t('别名'), ti.aliases.join(' / ')],
            [t('分类'), categoryNames(terms, ti.category_ids)],
            [t('机制'), ti.mechanics.join(t('、'))],
            [t('店内标签'), ti.staff_tags.join(t('、'))],
            [t('评分人数'), ti.rating?.count ? t('{{count}} 人', { count: ti.rating.count }) : ''],
            [
              t('基础作品'),
              ti.base && (
                <Button variant='text' onClick={() => onOpen(ti.base!.id)}>
                  {`${ti.base.code} ${ti.base.name}`}
                </Button>
              )
            ],
            [
              t('扩展'),
              ti.expansions.length > 0 && (
                <span className='detail-toolbar'>
                  {ti.expansions.map((e) => (
                    <Button key={e.id} variant='text' onClick={() => onOpen(e.id)}>{`${e.code} ${e.name}`}</Button>
                  ))}
                </span>
              )
            ]
          ]}
        />
        {ti.rules_summary && (
          <Typography.Paragraph className='detail-rules' style={{ margin: '12px 0 0' }} ellipsis={{ row: 4, expandable: true }}>
            {ti.rules_summary}
          </Typography.Paragraph>
        )}
      </Section>

      <Section
        title={t('版本 · {{n}}', { n: ti.editions.length })}
        flush={ti.editions.length > 0}
        extra={
          <Button variant='text' onClick={() => setEd({ name: '', language: DEFAULT_LANGUAGE, publisher: '', code: '' })}>
            {t('＋ 新增版本')}
          </Button>
        }
      >
        {ti.editions.length === 0 ? (
          <Empty>{t('还没有版本；先新增一个版本，才能入库')}</Empty>
        ) : (
          <Table
            rowKey='id'
            size='small'
            data={ti.editions}
            columns={[
              { colKey: 'code', title: t('编号') },
              { colKey: 'name', title: t('名称') },
              { colKey: 'language', title: t('语言') },
              { colKey: 'publisher', title: t('出版社'), cell: ({ row }: { row: Schemas['EditionOut'] }) => row.publisher || '—' },
              {
                colKey: 'op',
                title: '',
                align: 'right',
                cell: ({ row }: { row: Schemas['EditionOut'] }) => (
                  <Button variant='text' onClick={() => setEd({ ...row, publisher: row.publisher ?? '', code: row.code })}>
                    {t('编辑')}
                  </Button>
                )
              }
            ]}
          />
        )}
      </Section>

      <Section
        title={t('版本关系')}
        flush={ti.relations.length > 0}
        extra={
          <Button variant='text' disabled={!ti.editions.length} onClick={() => setRel({ kind: 'REQUIRES', from: ti.editions[0]?.id })}>
            {t('＋ 新增关系')}
          </Button>
        }
      >
        {ti.relations.length === 0 ? (
          <Empty>{t('没有依赖或兼容关系')}</Empty>
        ) : (
          <Table
            rowKey='id'
            size='small'
            data={ti.relations}
            columns={[
              { colKey: 'from_code', title: t('版本') },
              { colKey: 'kind', title: t('关系'), cell: ({ row }: { row: Schemas['RelationOut'] }) => dictLabel('gam.relation_kind', row.kind) },
              { colKey: 'to_code', title: t('对方版本') },
              {
                colKey: 'op',
                title: '',
                align: 'right',
                cell: ({ row }: { row: Schemas['RelationOut'] }) => (
                  <Popconfirm content={t('删除这条关系？')} onConfirm={() => delRel.mutate(row.id)}>
                    <Button variant='text' theme='danger'>
                      {t('删除')}
                    </Button>
                  </Popconfirm>
                )
              }
            ]}
          />
        )}
      </Section>

      <Dialog
        visible={!!ed}
        header={ed?.id ? t('编辑版本 {{code}}', { code: ed.code }) : t('新增版本')}
        onClose={() => setEd(undefined)}
        confirmLoading={saveEd.isPending}
        onConfirm={() => ed && saveEd.mutate(ed, { onSuccess: () => setEd(undefined) })}
      >
        {ed && (
          <Space direction='vertical' style={{ width: '100%' }}>
            {!ed.id && <Input label={t('编号：')} placeholder={t('留空自动分配')} value={ed.code} onChange={(v) => setEd({ ...ed, code: String(v) })} />}
            <Input label={t('名称：')} placeholder={t('例如 中文版、二版')} value={ed.name} onChange={(v) => setEd({ ...ed, name: String(v) })} />
            <Input label={t('语言：')} value={ed.language} onChange={(v) => setEd({ ...ed, language: String(v) })} />
            <Input label={t('出版社：')} value={ed.publisher} onChange={(v) => setEd({ ...ed, publisher: String(v) })} />
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!rel}
        header={t('新增版本关系')}
        onClose={() => setRel(undefined)}
        confirmLoading={addRel.isPending}
        onConfirm={() => rel?.from && rel.to && addRel.mutate(rel, { onSuccess: () => setRel(undefined) })}
      >
        {rel && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Select label={t('本作品版本：')} value={rel.from} options={ti.editions.map((e) => ({ label: `${e.code} ${e.name}`, value: e.id }))} onChange={(v) => setRel({ ...rel, from: String(v) })} />
            <Select
              label={t('关系：')}
              value={rel.kind}
              options={dictOptions('gam.relation_kind')}
              onChange={(v) => setRel({ ...rel, kind: v as RelationKind })}
            />
            <Select
              label={t('对方作品：')}
              filterable
              value={rel.titleId}
              options={titles.map((x) => ({ label: `${x.code} ${x.name}`, value: x.id }))}
              onChange={(v) => setRel({ ...rel, titleId: String(v), to: undefined })}
            />
            <Select
              label={t('对方版本：')}
              value={rel.to}
              disabled={!target}
              options={(target?.editions ?? []).map((e) => ({ label: `${e.code} ${e.name}`, value: e.id }))}
              onChange={(v) => setRel({ ...rel, to: String(v) })}
            />
          </Space>
        )}
      </Dialog>
    </Detail>
  )
}
