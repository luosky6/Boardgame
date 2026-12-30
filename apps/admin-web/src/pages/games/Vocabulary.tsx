import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Dialog, Input, InputNumber, MessagePlugin, Select, Space, Switch, Table, Tag, Typography } from 'tdesign-react'
import { api, errorText, unwrap } from '../../api'
import { useT } from '../../i18n'
import { useWrite } from '../common'
import { useAliases, useTerms, type Term } from './shared'

type Kind = Term['kind']
interface Form {
  id?: string
  kind: Kind
  name: string
  sort: number
  active: boolean
  parent_id?: string | null
}

/** 词表：机制、推荐标签、大类和细分（S54）。停用的词不能再被新选，已关联的作品保留。机制另有集石名称对照（S28d） */
export function Vocabulary() {
  const { t } = useT()
  const { data = [] } = useTerms()
  const qc = useQueryClient()
  const [edit, setEdit] = useState<Form>()
  const save = useWrite(
    (f: Form) =>
      unwrap(
        f.id
          ? api.PUT('/api/v1/gam/vocabulary/{term_id}', {
              params: { path: { term_id: f.id } },
              body: { name: f.name, sort: f.sort, active: f.active }
            })
          : api.POST('/api/v1/gam/vocabulary', { body: { kind: f.kind, name: f.name, sort: f.sort, parent_id: f.parent_id ?? null } })
      ),
    [['gam']]
  )
  const { data: aliases = [] } = useAliases()
  const [adding, setAdding] = useState<{ term_id: string; alias: string }>()
  const addAlias = useWrite((a: { term_id: string; alias: string }) => unwrap(api.POST('/api/v1/gam/mechanic-aliases', { body: a })), [['gam', 'aliases']])
  const removeAlias = useWrite(
    (id: string) => unwrap(api.DELETE('/api/v1/gam/mechanic-aliases/{alias_id}', { params: { path: { alias_id: id } } })),
    [['gam', 'aliases']],
    t('已删除')
  )
  const loadDefaults = useMutation({
    mutationFn: () => unwrap(api.POST('/api/v1/gam/mechanic-aliases/load-defaults')),
    onSuccess: (r) => {
      MessagePlugin.success(t('补了 {{added}} 个集石名称；已有的 {{kept}} 个没有改动，本店没有对应机制的 {{skipped}} 个跳过', { ...r }))
      qc.invalidateQueries({ queryKey: ['gam', 'aliases'] })
    },
    onError: (e) => {
      MessagePlugin.error(errorText(e))
    }
  })
  const loadCategories = useMutation({
    mutationFn: () => unwrap(api.POST('/api/v1/gam/vocabulary/load-default-categories')),
    onSuccess: (r) => {
      MessagePlugin.success(t('补了 {{added}} 个分类，给 {{classified}} 款桌游归了类', { ...r }))
      qc.invalidateQueries({ queryKey: ['gam'] })
    },
    onError: (e) => {
      MessagePlugin.error(errorText(e))
    }
  })
  const categories = data.filter((it) => it.kind === 'CATEGORY')
  const categoryName = (id?: string | null) => categories.find((it) => it.id === id)?.name ?? ''
  const newTitle: Record<Kind, string> = { MECHANIC: t('新增机制'), STAFF_TAG: t('新增推荐标签'), CATEGORY: t('新增大类'), SUBCATEGORY: t('新增细分') }
  /** 每个机制对应的集石名称：从集石填写作品时按它自动对上 */
  const aliasCell = (row: Term) => {
    const submit = () => {
      const alias = adding?.alias.trim()
      if (alias) addAlias.mutate({ term_id: row.id, alias }, { onSuccess: () => setAdding(undefined) })
    }
    return (
      <Space size='small' breakLine align='center'>
        {aliases
          .filter((a) => a.term_id === row.id)
          .map((a) => (
            <Tag key={a.id} closable onClose={() => removeAlias.mutate(a.id)}>
              {a.alias}
            </Tag>
          ))}
        {adding?.term_id === row.id ? (
          <Space size='small'>
            <Input autofocus size='small' style={{ width: 140 }} maxlength={32} placeholder={t('集石上的名称')} value={adding.alias} onChange={(v) => setAdding({ ...adding, alias: String(v) })} onEnter={submit} />
            <Button size='small' loading={addAlias.isPending} disabled={!adding.alias.trim()} onClick={submit}>
              {t('添加')}
            </Button>
            <Button size='small' variant='text' onClick={() => setAdding(undefined)}>
              {t('取消')}
            </Button>
          </Space>
        ) : (
          row.active && (
            <Button size='small' variant='text' theme='primary' onClick={() => setAdding({ term_id: row.id, alias: '' })}>
              {t('＋ 集石名称')}
            </Button>
          )
        )}
      </Space>
    )
  }
  /** 细分按大类排在一起 */
  const rows = (kind: Kind) => {
    const list = data.filter((it) => it.kind === kind)
    if (kind !== 'SUBCATEGORY') return list
    const order = new Map(categories.map((c, i) => [c.id, i]))
    return [...list].sort((a, b) => (order.get(a.parent_id ?? '') ?? 0) - (order.get(b.parent_id ?? '') ?? 0))
  }
  const section = (kind: Kind, title: string) => (
    <Space direction='vertical' style={{ width: '100%' }}>
      <Space align='center'>
        <Typography.Title level='h6'>{title}</Typography.Title>
        <Button size='small' onClick={() => setEdit({ kind, name: '', sort: 0, active: true, parent_id: kind === 'SUBCATEGORY' ? categories.find((it) => it.active)?.id : null })}>
          {t('新增')}
        </Button>
        {kind === 'MECHANIC' && (
          <Button size='small' variant='outline' loading={loadDefaults.isPending} onClick={() => loadDefaults.mutate()}>
            {t('载入默认对照')}
          </Button>
        )}
        {kind === 'CATEGORY' && (
          <Button size='small' variant='outline' loading={loadCategories.isPending} onClick={() => loadCategories.mutate()}>
            {t('载入默认分类')}
          </Button>
        )}
      </Space>
      {kind === 'CATEGORY' && (
        <Typography.Text theme='secondary'>{t('顾客在“全部桌游”里先选大类，再选细分。"载入默认分类"只补缺的，已经选过分类的桌游不改；不要的分类请停用，改了名字的会按原名重新补上。')}</Typography.Text>
      )}
      {kind === 'MECHANIC' && (
        <Typography.Text theme='secondary'>{t('从集石填写作品时，按"集石上的名称"自动选上机制；"载入默认对照"只补缺的，不改已有的。')}</Typography.Text>
      )}
      <Table
        rowKey='id'
        size='small'
        data={rows(kind)}
        columns={[
          { colKey: 'name', title: t('名称'), ...(kind === 'MECHANIC' ? { width: 140 } : {}) },
          ...(kind === 'MECHANIC' ? [{ colKey: 'aliases', title: t('集石上的名称'), cell: ({ row }: { row: Term }) => aliasCell(row) }] : []),
          ...(kind === 'SUBCATEGORY' ? [{ colKey: 'parent_id', title: t('所属大类'), cell: ({ row }: { row: Term }) => categoryName(row.parent_id) }] : []),
          { colKey: 'sort', title: t('排序'), width: 80 },
          {
            colKey: 'active',
            title: t('状态'),
            width: 110,
            cell: ({ row }: { row: Term }) => (row.active ? <Tag theme='success'>{t('使用中')}</Tag> : <Tag>{t('已停用')}</Tag>)
          },
          {
            colKey: 'op',
            title: t('操作'),
            width: 100,
            cell: ({ row }: { row: Term }) => (
              <Button variant='text' onClick={() => setEdit({ ...row })}>
                {t('编辑')}
              </Button>
            )
          }
        ]}
      />
    </Space>
  )
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      {section('CATEGORY', t('大类'))}
      {section('SUBCATEGORY', t('细分'))}
      {section('MECHANIC', t('机制'))}
      {section('STAFF_TAG', t('推荐标签'))}
      <Dialog
        visible={!!edit}
        header={edit?.id ? t('编辑词') : edit ? newTitle[edit.kind] : ''}
        onClose={() => setEdit(undefined)}
        confirmLoading={save.isPending}
        onConfirm={() => edit && save.mutate(edit, { onSuccess: () => setEdit(undefined) })}
      >
        {edit && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input label={t('名称：')} maxlength={32} value={edit.name} onChange={(v) => setEdit({ ...edit, name: String(v) })} />
            {edit.kind === 'SUBCATEGORY' && (
              <Select
                label={t('所属大类：')}
                disabled={!!edit.id}
                value={edit.parent_id ?? undefined}
                options={categories.filter((it) => it.active || it.id === edit.parent_id).map((it) => ({ label: it.name, value: it.id }))}
                onChange={(v) => setEdit({ ...edit, parent_id: v as string })}
              />
            )}
            <InputNumber label={t('排序：')} value={edit.sort} onChange={(v) => setEdit({ ...edit, sort: Number(v) })} />
            {edit.id && (
              <Space align='center'>
                <span>{t('使用中')}</span>
                <Switch value={edit.active} onChange={(v) => setEdit({ ...edit, active: !!v })} />
              </Space>
            )}
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
