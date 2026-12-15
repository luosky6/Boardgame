import { useState } from 'react'
import { Button, Dialog, Input, InputNumber, Space, Switch, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { useT } from '../../i18n'
import { useWrite } from '../common'
import { useTerms, type Term } from './shared'

type Kind = Term['kind']
interface Form {
  id?: string
  kind: Kind
  name: string
  sort: number
  active: boolean
}

/** 词表：机制、推荐标签。停用的词不能再被新选，已关联的作品保留 */
export function Vocabulary() {
  const { t } = useT()
  const { data = [] } = useTerms()
  const [edit, setEdit] = useState<Form>()
  const save = useWrite(
    (f: Form) =>
      unwrap(
        f.id
          ? api.PUT('/api/v1/gam/vocabulary/{term_id}', {
              params: { path: { term_id: f.id } },
              body: { name: f.name, sort: f.sort, active: f.active }
            })
          : api.POST('/api/v1/gam/vocabulary', { body: { kind: f.kind, name: f.name, sort: f.sort } })
      ),
    [['gam']]
  )
  const section = (kind: Kind, title: string) => (
    <Space direction='vertical' style={{ width: '100%' }}>
      <Space align='center'>
        <Typography.Title level='h6'>{title}</Typography.Title>
        <Button size='small' onClick={() => setEdit({ kind, name: '', sort: 0, active: true })}>
          {t('新增')}
        </Button>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={data.filter((it) => it.kind === kind)}
        columns={[
          { colKey: 'name', title: t('名称') },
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
      {section('MECHANIC', t('机制'))}
      {section('STAFF_TAG', t('推荐标签'))}
      <Dialog
        visible={!!edit}
        header={edit?.id ? t('编辑词') : edit?.kind === 'MECHANIC' ? t('新增机制') : t('新增推荐标签')}
        onClose={() => setEdit(undefined)}
        confirmLoading={save.isPending}
        onConfirm={() => edit && save.mutate(edit, { onSuccess: () => setEdit(undefined) })}
      >
        {edit && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input label={t('名称：')} maxlength={32} value={edit.name} onChange={(v) => setEdit({ ...edit, name: String(v) })} />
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
