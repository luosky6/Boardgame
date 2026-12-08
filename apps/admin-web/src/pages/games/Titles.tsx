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
  Radio,
  Select,
  Space,
  Table,
  Tag,
  Textarea,
  Typography
} from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'
import { players, RELATION, useAllTitles, useTerms, useTitle, type TitleBrief, type TitleDetail } from './shared'

type Kind = TitleBrief['kind']
type Arrival = NonNullable<TitleBrief['arrival_status']>
type ShipPrecision = 'NONE' | 'MONTH' | 'DAY'
type RelationKind = keyof typeof RELATION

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

export const ARRIVAL: Record<Arrival, string> = { ARRIVED: '已到店', CROWDFUNDING: '众筹中', IN_TRANSIT: '在路上' }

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

function body(f: TitleForm) {
  return {
    name: f.name,
    aliases: f.aliases.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
    difficulty: f.difficulty,
    min_players: f.min_players,
    max_players: f.max_players,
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
  const [q, setQ] = useState('')
  const { data = [], isLoading } = useAllTitles()
  const [edit, setEdit] = useState<TitleForm>()
  const [openId, setOpenId] = useState<string>()
  const keyword = q.trim().toLowerCase()
  const rows = keyword ? data.filter((t) => t.name.toLowerCase().includes(keyword) || t.code.toLowerCase().includes(keyword)) : data

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space>
        <Input placeholder='按名称或编号过滤' value={q} onChange={(v) => setQ(String(v))} clearable style={{ width: 260 }} />
        <Button onClick={() => setEdit({ ...EMPTY })}>新增作品</Button>
      </Space>
      <Table
        rowKey='id'
        loading={isLoading}
        data={[...rows].sort((a, b) => a.code.localeCompare(b.code))}
        pagination={{ defaultPageSize: 20 }}
        columns={[
          { colKey: 'code', title: '编号', width: 120 },
          {
            colKey: 'name',
            title: '名称',
            cell: ({ row }: { row: TitleBrief }) => (
              <Space size={4}>
                {row.name}
                {row.kind === 'EXPANSION' && <Tag size='small'>扩展</Tag>}
                {!row.listed && <Tag size='small' theme='warning'>未上架</Tag>}
                {row.arrival_status && row.arrival_status !== 'ARRIVED' && (
                  <Tag size='small' theme={row.arrival_status === 'CROWDFUNDING' ? 'warning' : 'primary'} variant='light'>
                    {ARRIVAL[row.arrival_status]}
                  </Tag>
                )}
              </Space>
            )
          },
          { colKey: 'players', title: '人数', width: 80, cell: ({ row }: { row: TitleBrief }) => players(row) },
          { colKey: 'duration_min', title: '时长', width: 80 },
          { colKey: 'difficulty', title: '难度', width: 70 },
          { colKey: 'mechanics', title: '机制', cell: ({ row }: { row: TitleBrief }) => row.mechanics.join('、') },
          { colKey: 'available_count', title: '在架', width: 70 },
          {
            colKey: 'op',
            title: '操作',
            width: 100,
            cell: ({ row }: { row: TitleBrief }) => (
              <Button variant='text' onClick={() => setOpenId(row.id)}>
                详情
              </Button>
            )
          }
        ]}
      />
      {edit && <TitleDialog form={edit} onClose={() => setEdit(undefined)} />}
      <Drawer visible={!!openId} size='720px' header='作品详情' footer={false} onClose={() => setOpenId(undefined)}>
        {openId && <TitlePanel id={openId} onEdit={(t) => setEdit(fromDetail(t))} onOpen={setOpenId} />}
      </Drawer>
    </Space>
  )
}

function TitleDialog({ form: initial, onClose }: { form: TitleForm; onClose: () => void }) {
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
    terms.filter((t) => t.kind === kind && (t.active || f.term_ids.includes(t.id))).map((t) => ({ label: t.active ? t.name : `${t.name}（已停用）`, value: t.id }))
  const pick = (kind: Schemas['TermOut']['kind'], ids: string[]) => {
    const other = f.term_ids.filter((id) => terms.find((t) => t.id === id)?.kind !== kind)
    set({ term_ids: [...other, ...ids] })
  }
  const chosen = (kind: Schemas['TermOut']['kind']) => f.term_ids.filter((id) => terms.find((t) => t.id === id)?.kind === kind)

  return (
    <Dialog
      visible
      width={640}
      header={f.id ? `编辑 ${f.code}` : '新增作品'}
      onClose={onClose}
      confirmLoading={save.isPending}
      onConfirm={() => save.mutate(f, { onSuccess: onClose })}
    >
      <Space direction='vertical' style={{ width: '100%' }}>
        {!f.id && (
          <Space align='center'>
            <Select
              label='类型：'
              value={f.kind}
              style={{ width: 200 }}
              options={[
                { label: '基础作品', value: 'BASE' },
                { label: '扩展', value: 'EXPANSION' }
              ]}
              onChange={(v) => set({ kind: v as Kind })}
            />
            {f.kind === 'EXPANSION' && (
              <Select
                label='所属基础作品：'
                filterable
                style={{ width: 300 }}
                value={f.base_title_id}
                options={titles.filter((t) => t.kind === 'BASE').map((t) => ({ label: `${t.code} ${t.name}`, value: t.id }))}
                onChange={(v) => set({ base_title_id: String(v) })}
              />
            )}
          </Space>
        )}
        {!f.id && <Input label='编号：' placeholder='留空自动分配' value={f.code} onChange={(v) => set({ code: String(v) })} />}
        <Input label='名称：' maxlength={64} value={f.name} onChange={(v) => set({ name: String(v) })} />
        <Input label='别名：' placeholder='多个用逗号分隔，用于搜索' value={f.aliases} onChange={(v) => set({ aliases: String(v) })} />
        <Space>
          <InputNumber label='人数：' min={1} max={99} value={f.min_players} onChange={(v) => set({ min_players: Number(v) })} />
          <InputNumber label='至' min={1} max={99} value={f.max_players} onChange={(v) => set({ max_players: Number(v) })} />
        </Space>
        <Space>
          <InputNumber label='时长（分钟）：' min={1} max={1440} value={f.duration_min} onChange={(v) => set({ duration_min: Number(v) })} />
          <InputNumber label='难度（1~5）：' min={1} max={5} value={f.difficulty} onChange={(v) => set({ difficulty: Number(v) })} />
        </Space>
        <Select label='机制：' multiple filterable value={chosen('MECHANIC')} options={termOptions('MECHANIC')} onChange={(v) => pick('MECHANIC', v as string[])} />
        <Select label='推荐标签：' multiple filterable value={chosen('STAFF_TAG')} options={termOptions('STAFF_TAG')} onChange={(v) => pick('STAFF_TAG', v as string[])} />
        <Input label='封面图链接：' value={f.cover_url} onChange={(v) => set({ cover_url: String(v) })} />
        <Typography.Text>规则简介</Typography.Text>
        <Textarea maxlength={2000} autosize={{ minRows: 3 }} value={f.rules_summary} onChange={(v) => set({ rules_summary: String(v) })} />
        <Typography.Text>教学链接（每行一个：标题 | 链接）</Typography.Text>
        <Textarea autosize={{ minRows: 2 }} value={f.tutorial_links} onChange={(v) => set({ tutorial_links: String(v) })} />
        <Checkbox checked={f.listed} onChange={(v) => set({ listed: !!v })}>
          在顾客端上架
        </Checkbox>
        <ArrivalFields f={f} set={set} />
      </Space>
    </Dialog>
  )
}

/** 到店状态（S16 spec §2）：众筹中可填预计发货（到月或到日）；已到店可填到店日期 */
function ArrivalFields({ f, set }: { f: TitleForm; set: (p: Partial<TitleForm>) => void }) {
  return (
    <div style={{ borderTop: '1px solid var(--td-component-stroke)', paddingTop: 12, marginTop: 4 }}>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Typography.Text strong>到店状态</Typography.Text>
        <Radio.Group variant='default-filled' value={f.arrival_status} onChange={(v) => set({ arrival_status: v as Arrival })}>
          {(Object.keys(ARRIVAL) as Arrival[]).map((k) => (
            <Radio.Button key={k} value={k}>
              {ARRIVAL[k]}
            </Radio.Button>
          ))}
        </Radio.Group>
        {f.arrival_status === 'CROWDFUNDING' && (
          <Space align='center'>
            <span>预计发货：</span>
            <Radio.Group value={f.ship_precision} onChange={(v) => set({ ship_precision: v as ShipPrecision })}>
              <Radio value='NONE'>不填</Radio>
              <Radio value='MONTH'>到月</Radio>
              <Radio value='DAY'>到日</Radio>
            </Radio.Group>
            {f.ship_precision !== 'NONE' && (
              <DatePicker
                mode={f.ship_precision === 'MONTH' ? 'month' : 'date'}
                format={f.ship_precision === 'MONTH' ? 'YYYY 年 M 月' : 'YYYY-MM-DD'}
                valueType='YYYY-MM-DD'
                value={f.ship_on}
                onChange={(v) => set({ ship_on: String(v ?? '') })}
              />
            )}
          </Space>
        )}
        {f.arrival_status === 'ARRIVED' && (
          <Space align='center'>
            <span>到店日期：</span>
            <DatePicker valueType='YYYY-MM-DD' value={f.arrived_on} clearable onChange={(v) => set({ arrived_on: String(v ?? '') })} />
          </Space>
        )}
        <Typography.Text theme='secondary'>
          {f.arrival_status === 'ARRIVED'
            ? '到店日期在最近 30 天内（可在规则 · 桌游库里改）的作品显示在顾客端"最新到店"。登记第一盒库存时自动记当天。'
            : '即将到店的作品不进顾客端完整列表，只显示在"即将到店"；顾客可以加入想玩，到店上架后提醒。登记库存时自动改为已到店。'}
        </Typography.Text>
      </Space>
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
  const { data: t } = useTitle(id)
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
    '已删除'
  )
  if (!t) return null
  return (
    <Space direction='vertical' style={{ width: '100%' }}>
      <Space align='center'>
        <Typography.Title level='h5'>
          {t.code} {t.name}
        </Typography.Title>
        <Button size='small' onClick={() => onEdit(t)}>
          编辑
        </Button>
      </Space>
      {t.cover_url && <img src={t.cover_url} alt='封面' style={{ maxWidth: 240, maxHeight: 240, objectFit: 'contain' }} />}
      {t.aliases.length > 0 && <Typography.Text theme='secondary'>别名：{t.aliases.join(' / ')}</Typography.Text>}
      <Typography.Text theme='secondary'>
        {ARRIVAL[t.arrival_status ?? 'ARRIVED']}
        {t.arrival_status === 'ARRIVED' && t.arrived_on ? `（${t.arrived_on} 到店）` : ''}
        {t.ship_on ? `（预计 ${t.ship_precision === 'MONTH' ? t.ship_on.slice(0, 7) : t.ship_on} 发货）` : ''} · {players(t)} 人 · {t.duration_min}{' '}
        分钟 · 难度 {t.difficulty} · 在架 {t.available_count} 盒
        {t.rating?.count ? ` · 评分 ${t.rating.avg ?? '人数不足'}（${t.rating.count} 人）` : ''}
        {t.mechanics.length ? ` · ${t.mechanics.join('、')}` : ''}
        {t.staff_tags.length ? ` · 标签：${t.staff_tags.join('、')}` : ''}
      </Typography.Text>
      {t.rules_summary && <Typography.Paragraph ellipsis={{ row: 4, expandable: true }}>{t.rules_summary}</Typography.Paragraph>}
      {t.base && (
        <Typography.Text>
          基础作品：<Button variant='text' onClick={() => onOpen(t.base!.id)}>{`${t.base.code} ${t.base.name}`}</Button>
        </Typography.Text>
      )}
      {t.expansions.length > 0 && (
        <Space size={4} breakLine>
          扩展：
          {t.expansions.map((e) => (
            <Button key={e.id} variant='text' onClick={() => onOpen(e.id)}>{`${e.code} ${e.name}`}</Button>
          ))}
        </Space>
      )}

      <Space align='center'>
        <Typography.Title level='h6'>版本</Typography.Title>
        <Button size='small' onClick={() => setEd({ name: '', language: '中文', publisher: '', code: '' })}>
          新增版本
        </Button>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={t.editions}
        columns={[
          { colKey: 'code', title: '编号' },
          { colKey: 'name', title: '名称' },
          { colKey: 'language', title: '语言' },
          { colKey: 'publisher', title: '出版社' },
          {
            colKey: 'op',
            title: '操作',
            cell: ({ row }: { row: Schemas['EditionOut'] }) => (
              <Button variant='text' onClick={() => setEd({ ...row, publisher: row.publisher ?? '', code: row.code })}>
                编辑
              </Button>
            )
          }
        ]}
      />

      <Space align='center'>
        <Typography.Title level='h6'>版本关系</Typography.Title>
        <Button size='small' disabled={!t.editions.length} onClick={() => setRel({ kind: 'REQUIRES', from: t.editions[0]?.id })}>
          新增关系
        </Button>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={t.relations}
        empty='暂无'
        columns={[
          { colKey: 'from_code', title: '版本' },
          { colKey: 'kind', title: '关系', cell: ({ row }: { row: Schemas['RelationOut'] }) => RELATION[row.kind] },
          { colKey: 'to_code', title: '对方版本' },
          {
            colKey: 'op',
            title: '操作',
            cell: ({ row }: { row: Schemas['RelationOut'] }) => (
              <Popconfirm content='删除这条关系？' onConfirm={() => delRel.mutate(row.id)}>
                <Button variant='text' theme='danger'>
                  删除
                </Button>
              </Popconfirm>
            )
          }
        ]}
      />

      <Dialog
        visible={!!ed}
        header={ed?.id ? `编辑版本 ${ed.code}` : '新增版本'}
        onClose={() => setEd(undefined)}
        confirmLoading={saveEd.isPending}
        onConfirm={() => ed && saveEd.mutate(ed, { onSuccess: () => setEd(undefined) })}
      >
        {ed && (
          <Space direction='vertical' style={{ width: '100%' }}>
            {!ed.id && <Input label='编号：' placeholder='留空自动分配' value={ed.code} onChange={(v) => setEd({ ...ed, code: String(v) })} />}
            <Input label='名称：' placeholder='例如 中文版、二版' value={ed.name} onChange={(v) => setEd({ ...ed, name: String(v) })} />
            <Input label='语言：' value={ed.language} onChange={(v) => setEd({ ...ed, language: String(v) })} />
            <Input label='出版社：' value={ed.publisher} onChange={(v) => setEd({ ...ed, publisher: String(v) })} />
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!rel}
        header='新增版本关系'
        onClose={() => setRel(undefined)}
        confirmLoading={addRel.isPending}
        onConfirm={() => rel?.from && rel.to && addRel.mutate(rel, { onSuccess: () => setRel(undefined) })}
      >
        {rel && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Select label='本作品版本：' value={rel.from} options={t.editions.map((e) => ({ label: `${e.code} ${e.name}`, value: e.id }))} onChange={(v) => setRel({ ...rel, from: String(v) })} />
            <Select
              label='关系：'
              value={rel.kind}
              options={Object.entries(RELATION).map(([value, label]) => ({ label, value }))}
              onChange={(v) => setRel({ ...rel, kind: v as RelationKind })}
            />
            <Select
              label='对方作品：'
              filterable
              value={rel.titleId}
              options={titles.map((x) => ({ label: `${x.code} ${x.name}`, value: x.id }))}
              onChange={(v) => setRel({ ...rel, titleId: String(v), to: undefined })}
            />
            <Select
              label='对方版本：'
              value={rel.to}
              disabled={!target}
              options={(target?.editions ?? []).map((e) => ({ label: `${e.code} ${e.name}`, value: e.id }))}
              onChange={(v) => setRel({ ...rel, to: String(v) })}
            />
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
