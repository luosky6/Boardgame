import { dictLabel, refreshDicts, type DictColor } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Dialog, Input, InputNumber, Popconfirm, Select, Space, Switch, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { Pill } from '../../components/Detail'
import { TONE } from '../../dicts'
import { N_, pickText, tt, useT } from '../../i18n'
import { useSession } from '../../session'
import { useWrite } from '../common'

type DictType = Schemas['DictTypeManage']
type Item = Schemas['DictItemManage']
type Form = Omit<Schemas['DictItemUpdate'], 'version'> & { value: string; origin?: Item }

const COLOR_NAME: [DictColor, string][] = [
  ['gray', N_('灰色')],
  ['brand', N_('主色')],
  ['green', N_('绿色')],
  ['orange', N_('橙色')],
  ['red', N_('红色')],
  ['violet', N_('紫色')]
]
const VALUE = /^[A-Z0-9_]{1,16}$/
const full = { width: '100%' } as const

/** M-06「数据字典」（S28c，PLT-12）：改状态和类型的名称、颜色、排序；团购平台、采购渠道、维护类型可以新增 */
export function DictRules() {
  const { t } = useT()
  const canEdit = useSession().can('plt.config.manage')
  const { data } = useQuery({ queryKey: ['dicts-manage'], queryFn: () => unwrap(api.GET('/api/v1/plt/dicts/manage')) })
  const types: DictType[] = data ?? []
  const [picked, setPicked] = useState('')
  const [form, setForm] = useState<Form>()
  const cur = types.find((x) => x.code === picked) ?? types[0]
  // 保存后本人页面上的名称和颜色立即更新
  const applied = () => {
    setForm(undefined)
    void refreshDicts()
  }
  const save = useWrite(
    ({ value, origin, ...rest }: Form) => {
      const body = { ...rest, label_en: rest.label_en?.trim() || null, label_ja: rest.label_ja?.trim() || null }
      if (origin)
        return unwrap(
          api.PUT('/api/v1/plt/dicts/{type_code}/items/{value}', {
            params: { path: { type_code: origin.type_code, value } },
            body: { ...body, version: origin.version }
          })
        )
      const { active: _active, ...create } = body
      return unwrap(api.POST('/api/v1/plt/dicts/{type_code}/items', { params: { path: { type_code: cur.code } }, body: { ...create, value } }))
    },
    [['dicts-manage']]
  )
  const reset = useWrite(
    (x: Item) =>
      unwrap(
        api.POST('/api/v1/plt/dicts/{type_code}/items/{value}/reset', {
          params: { path: { type_code: x.type_code, value: x.value } },
          body: { version: x.version }
        })
      ),
    [['dicts-manage']],
    t('已恢复默认')
  )
  if (!cur) return null

  const origin = form?.origin
  // 改了中文而译文没动：提醒检查，不拦保存
  const staleText = !!origin && form.label !== origin.label && (form.label_en ?? '') === (origin.label_en ?? '') && (form.label_ja ?? '') === (origin.label_ja ?? '')
  const canDisable = (x: Item) => !x.required && (!x.is_system || cur.extendable)
  const modules = [...new Set(types.map((x) => x.module))]
  return (
    <Space direction='vertical' style={{ ...full, paddingTop: 16 }}>
      <Typography.Text theme='secondary'>
        {t('这里改的是状态和类型显示的名称、颜色，所有页面都会跟着变，历史记录里的状态名也一样；已经发出的通知和已生成的订单行不变。')}
      </Typography.Text>
      <div className='m06-dict'>
        <nav className='m06-dict__nav'>
          {modules.map((m) => (
            <div key={m}>
              <div className='m06-dict__module'>{dictLabel('plt.audit_module', `${m}.`)}</div>
              {types
                .filter((x) => x.module === m)
                .map((x) => (
                  <button key={x.code} type='button' className={`m06-dict__type${x.code === cur.code ? ' is-on' : ''}`} onClick={() => setPicked(x.code)}>
                    {tt(x.name)}
                  </button>
                ))}
            </div>
          ))}
        </nav>
        <div className='m06-dict__main'>
          <Space align='center'>
            <Typography.Text strong>{tt(cur.name)}</Typography.Text>
            {cur.color_mode === 'LOCKED' && <Tag>{t('颜色固定')}</Tag>}
            {cur.extendable && canEdit && (
              <Button variant='outline' onClick={() => setForm({ value: '', label: '', label_en: '', label_ja: '', color: null, sort: 500, active: true })}>
                {t('新增')}
              </Button>
            )}
          </Space>
          <Table
            rowKey='value'
            size='small'
            data={cur.items}
            columns={[
              {
                colKey: 'label',
                title: t('名称'),
                width: 140,
                cell: ({ row }: { row: Item }) => {
                  const name = pickText({ zh: row.label, en: row.label_en, ja: row.label_ja })
                  return row.color ? <Pill tone={TONE[row.color as DictColor]}>{name}</Pill> : name
                }
              },
              { colKey: 'value', title: t('键值'), width: 160 },
              { colKey: 'sort', title: t('排序'), width: 70 },
              {
                colKey: 'active',
                title: t('状态'),
                width: 100,
                cell: ({ row }: { row: Item }) => (row.active ? <Tag theme='success'>{t('使用中')}</Tag> : <Tag>{t('已停用')}</Tag>)
              },
              ...(canEdit
                ? [
                    {
                      colKey: 'op',
                      fixed: 'right' as const,
                      title: t('操作'),
                      width: 80,
                      cell: ({ row }: { row: Item }) => (
                        <Button variant='text' onClick={() => setForm({ ...row, color: row.color as DictColor | null, origin: row })}>
                          {t('编辑')}
                        </Button>
                      )
                    }
                  ]
                : [])
            ]}
          />
        </div>
      </div>
      <Dialog
        visible={!!form}
        header={origin ? t('编辑：{{name}}', { name: origin.label }) : t('新增{{name}}', { name: tt(cur.name) })}
        onClose={() => setForm(undefined)}
        confirmLoading={save.isPending}
        confirmBtn={{ content: t('保存'), disabled: !form?.label.trim() || !(origin || VALUE.test(form.value)) }}
        onConfirm={() => form && save.mutate(pick(form), { onSuccess: applied })}
      >
        {form && (
          <Space direction='vertical' style={full}>
            {!origin && (
              <Input
                label={t('键值：')}
                maxlength={16}
                placeholder={t('大写字母、数字、下划线，建好后不能改')}
                value={form.value}
                onChange={(v) => setForm({ ...form, value: String(v).toUpperCase() })}
              />
            )}
            <Input label={t('名称（中文）：')} maxlength={20} value={form.label} onChange={(v) => setForm({ ...form, label: String(v) })} />
            <Input label={t('名称（英文）：')} maxlength={40} value={form.label_en ?? ''} onChange={(v) => setForm({ ...form, label_en: String(v) })} />
            <Input label={t('名称（日文）：')} maxlength={40} value={form.label_ja ?? ''} onChange={(v) => setForm({ ...form, label_ja: String(v) })} />
            <Typography.Text theme={staleText ? 'warning' : 'secondary'}>{t('改了中文后，请同时检查英文和日文；不填就显示中文。')}</Typography.Text>
            {cur.color_mode === 'EDITABLE' && (
              <Select
                label={t('颜色：')}
                value={form.color ?? 'gray'}
                options={COLOR_NAME.map(([value, name]) => ({ value, label: t(name) }))}
                onChange={(v) => setForm({ ...form, color: v as DictColor })}
              />
            )}
            <InputNumber label={t('排序：')} min={0} max={9999} value={form.sort} onChange={(v) => setForm({ ...form, sort: Number(v) || 0 })} />
            {origin && canDisable(origin) && (
              <Space align='center'>
                <Typography.Text>{t('可以选用（停用后不能再选，旧记录照常显示）')}</Typography.Text>
                <Switch value={form.active} onChange={(v) => setForm({ ...form, active: Boolean(v) })} />
              </Space>
            )}
            {origin?.is_system && (
              <Popconfirm content={t('名称、颜色、排序都恢复成系统默认，确定？')} onConfirm={() => reset.mutate(origin, { onSuccess: applied })}>
                <Button variant='outline' loading={reset.isPending}>
                  {t('恢复默认')}
                </Button>
              </Popconfirm>
            )}
          </Space>
        )}
      </Dialog>
    </Space>
  )
}

/** 只提交接口认识的字段（列表行还带着模块、是否内置等） */
const pick = ({ value, label, label_en, label_ja, color, sort, active, origin }: Form): Form => ({ value, label, label_en, label_ja, color, sort, active, origin })
