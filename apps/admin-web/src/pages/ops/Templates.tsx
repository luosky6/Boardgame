import { dictLabel, dictOptions } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, Dialog, Input, InputNumber, Radio, Space, Switch, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'
import { fmtYmdHm, useT } from '../../i18n'

type Template = Schemas['ChecklistTemplateOut']
type Form = { id?: string; name: string; kind: Template['kind']; items: { key?: string | null; text: string }[]; active: boolean; sort: number }

const EMPTY: Form = { name: '', kind: 'DAILY', items: [{ text: '' }], active: true, sort: 0 }

/**
 * M-10 模板 · 检查清单模板（S8b spec §3，`ops.checklist.template`）。
 * 条目改文字时 key 不变；当天已开始的清单用的是快照，改模板从下一次执行起生效。
 */
export function TemplatesPage() {
  const { t } = useT()
  const { data = [] } = useQuery({ queryKey: ['checklist-templates'], queryFn: () => unwrap(api.GET('/api/v1/ops/checklist-templates')) })
  const [form, setForm] = useState<Form>()

  const save = useWrite(
    async (f: Form) => {
      const body = { name: f.name, kind: f.kind, items: f.items.filter((i) => i.text.trim()), active: f.active, sort: f.sort }
      if (f.id) return unwrap(api.PUT('/api/v1/ops/checklist-templates/{template_id}', { params: { path: { template_id: f.id } }, body }))
      return unwrap(api.POST('/api/v1/ops/checklist-templates', { body }))
    },
    [['checklist-templates']],
    t('已保存')
  )

  const setItem = (i: number, text: string) => form && setForm({ ...form, items: form.items.map((it, j) => (j === i ? { ...it, text } : it)) })
  const move = (i: number, d: -1 | 1) => {
    if (!form) return
    const items = [...form.items]
    const j = i + d
    if (j < 0 || j >= items.length) return
    ;[items[i], items[j]] = [items[j], items[i]]
    setForm({ ...form, items })
  }

  return (
    <Card title={t('模板 · 检查清单')}>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space align='center'>
          <Button theme='primary' onClick={() => setForm({ ...EMPTY, items: [{ text: '' }] })}>
            {t('新建清单')}
          </Button>
          <Typography.Text theme='secondary'>{t('店员在小程序「每日检查」逐项勾选；当天已开始的清单不受修改影响。')}</Typography.Text>
        </Space>
        <Table
          rowKey='id'
          size='small'
          data={data}
          columns={[
            { colKey: 'kind', title: t('类别'), width: 80, cell: ({ row }) => dictLabel('ops.checklist_kind', row.kind) },
            { colKey: 'name', title: t('名称'), width: 160 },
            { colKey: 'items', title: t('条目'), cell: ({ row }) => row.items.map((i) => i.text).join(t('；')) },
            { colKey: 'active', title: t('状态'), width: 110, cell: ({ row }) => (row.active ? <Tag theme='success'>{t('启用')}</Tag> : <Tag>{t('停用')}</Tag>) },
            { colKey: 'updated_at', title: t('更新'), width: 170, cell: ({ row }) => fmtYmdHm(row.updated_at) },
            {
              colKey: 'op',
              title: t('操作'),
              width: 80,
              cell: ({ row }) => (
                <Button
                  variant='text'
                  theme='primary'
                  onClick={() => setForm({ id: row.id, name: row.name, kind: row.kind, items: row.items, active: row.active, sort: row.sort })}
                >
                  {t('编辑')}
                </Button>
              )
            }
          ]}
        />
      </Space>
      <Dialog
        header={form?.id ? t('编辑清单') : t('新建清单')}
        visible={!!form}
        width={640}
        confirmLoading={save.isPending}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input placeholder={t('名称（最多 30 字）')} maxlength={30} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            <Space align='center'>
              <Radio.Group value={form.kind} onChange={(v) => setForm({ ...form, kind: v as Form['kind'] })}>
                {dictOptions<Template['kind']>('ops.checklist_kind').map(({ value: k, label }) => (
                  <Radio.Button key={k} value={k}>
                    {label}
                  </Radio.Button>
                ))}
              </Radio.Group>
              <span>{t('排序')}</span>
              <InputNumber style={{ width: 100 }} min={0} max={999} value={form.sort} onChange={(v) => setForm({ ...form, sort: Number(v) })} />
              <span>{t('启用')}</span>
              <Switch value={form.active} onChange={(v) => setForm({ ...form, active: Boolean(v) })} />
            </Space>
            {form.items.map((it, i) => (
              <Space key={it.key ?? `new-${i}`} align='center' style={{ width: '100%' }}>
                <Input
                  style={{ width: 420 }}
                  placeholder={t('第 {{n}} 条（最多 60 字）', { n: i + 1 })}
                  maxlength={60}
                  value={it.text}
                  onChange={(v) => setItem(i, String(v))}
                />
                <Button variant='text' onClick={() => move(i, -1)}>
                  ↑
                </Button>
                <Button variant='text' onClick={() => move(i, 1)}>
                  ↓
                </Button>
                <Button variant='text' theme='danger' onClick={() => setForm({ ...form, items: form.items.filter((_, j) => j !== i) })}>
                  {t('删除')}
                </Button>
              </Space>
            ))}
            <Button variant='dashed' onClick={() => setForm({ ...form, items: [...form.items, { text: '' }] })}>
              {t('加一条')}
            </Button>
          </Space>
        )}
      </Dialog>
    </Card>
  )
}
