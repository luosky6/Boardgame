import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Dialog, Input, InputNumber, Select, Space, Switch, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useSession } from '../../session'
import { fmtTime, useWrite } from '../common'
import { MEMBER_FILTER, STAGE } from './labels'

type Rule = Schemas['AutomationRuleOut']
type Form = Schemas['AutomationRuleIn'] & { id?: string; version?: number; active?: boolean }

const EMPTY: Form = { name: '', stage: 'NEW', member_filter: 'ALL', min_m: 0, coupon_template_id: null, message: null, cooldown_days: 90 }

/** 自动化运营（MBR-09，S13b spec §4）：顾客进入某阶段时发券、发消息；新规则不补发 */
export function AutomationPanel() {
  const { can } = useSession()
  const [form, setForm] = useState<Form>()
  const [ruleFilter, setRuleFilter] = useState('')
  const rules = useQuery({ queryKey: ['mbr-automation-rules'], queryFn: () => unwrap(api.GET('/api/v1/mbr/automation-rules')) })
  const runs = useQuery({
    queryKey: ['mbr-automation-runs', ruleFilter],
    queryFn: () => unwrap(api.GET('/api/v1/mbr/automation-runs', { params: { query: { limit: 100, ...(ruleFilter ? { rule_id: ruleFilter } : {}) } } }))
  })
  const templates = useQuery({
    queryKey: ['coupon-templates'],
    queryFn: () => unwrap(api.GET('/api/v1/txn/admin/coupon-templates')),
    enabled: can('txn.pricing.manage')
  })
  const tplName = new Map((templates.data ?? []).map((t) => [t.id, t.name]))
  const save = useWrite(
    async (f: Form) => {
      const body = {
        name: f.name,
        stage: f.stage,
        member_filter: f.member_filter,
        min_m: f.min_m,
        coupon_template_id: f.coupon_template_id || null,
        message: f.message?.trim() || null,
        cooldown_days: f.cooldown_days
      }
      return f.id
        ? unwrap(api.PUT('/api/v1/mbr/automation-rules/{rule_id}', { params: { path: { rule_id: f.id } }, body: { ...body, active: f.active ?? true, version: f.version! } }))
        : unwrap(api.POST('/api/v1/mbr/automation-rules', { body }))
    },
    [['mbr-automation-rules']]
  )
  const edit = (r: Rule) =>
    setForm({
      id: r.id,
      version: r.version,
      active: r.active,
      name: r.name,
      stage: r.stage,
      member_filter: r.member_filter,
      min_m: r.min_m,
      coupon_template_id: r.coupon_template_id,
      message: r.message,
      cooldown_days: r.cooldown_days
    })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      {can('mbr.segment.manage') && (
        <Button size='small' style={{ width: 100 }} onClick={() => setForm({ ...EMPTY })}>
          新建规则
        </Button>
      )}
      <Table
        rowKey='id'
        size='small'
        data={rules.data ?? []}
        empty='还没有规则'
        columns={[
          {
            colKey: 'name',
            title: '规则',
            width: 160,
            cell: ({ row }) => (
              <Space size={4}>
                {row.name}
                {!row.active && <Tag size='small'>已停用</Tag>}
              </Space>
            )
          },
          {
            colKey: 'when',
            title: '条件',
            width: 220,
            cell: ({ row }) =>
              `进入「${STAGE[row.stage]}」· ${MEMBER_FILTER[row.member_filter]}${row.min_m ? ` · M ≥ ${row.min_m}` : ''}`
          },
          {
            colKey: 'action',
            title: '动作',
            cell: ({ row }) =>
              [row.coupon_template_id && `发券：${tplName.get(row.coupon_template_id) ?? '券模板'}`, row.message && `消息：${row.message}`].filter(Boolean).join('；')
          },
          { colKey: 'cooldown_days', title: '冷却', width: 80, cell: ({ row }) => `${row.cooldown_days} 天` },
          { colKey: 'audience', title: '当前该阶段人数', width: 120 },
          {
            colKey: 'op',
            title: '操作',
            width: 130,
            cell: ({ row }) => (
              <Space size={4}>
                <Button variant='text' theme='primary' onClick={() => setRuleFilter(row.id)}>
                  记录
                </Button>
                {can('mbr.segment.manage') && (
                  <Button variant='text' theme='primary' onClick={() => edit(row)}>
                    编辑
                  </Button>
                )}
              </Space>
            )
          }
        ]}
      />
      <Space align='center'>
        <Typography.Title level='h6' style={{ margin: 0 }}>
          执行记录{ruleFilter ? `（${rules.data?.find((r) => r.id === ruleFilter)?.name ?? ''}）` : '（最近 100 条）'}
        </Typography.Title>
        {ruleFilter && (
          <Button size='small' variant='text' onClick={() => setRuleFilter('')}>
            看全部
          </Button>
        )}
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={runs.data ?? []}
        empty='还没有执行过'
        columns={[
          { colKey: 'created_at', title: '时间', width: 170, cell: ({ row }) => fmtTime(row.created_at) },
          { colKey: 'rule_name', title: '规则', width: 140 },
          { colKey: 'user_code', title: '顾客', width: 100, cell: ({ row }) => row.user_code ?? '—' },
          { colKey: 'stage', title: '进入阶段', width: 90, cell: ({ row }) => STAGE[row.stage] },
          {
            colKey: 'status',
            title: '结果',
            cell: ({ row }) =>
              row.status === 'DONE' ? (
                [row.coupon_id && '已发券', row.notified && '已发消息'].filter(Boolean).join('、') || '完成'
              ) : (
                <Typography.Text theme='warning'>跳过：{row.reason}</Typography.Text>
              )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        画像每个营业日刷新一次；刷新时顾客进入某阶段，就执行对应的启用规则。门店第一次刷新只建基线，新规则不补发；同一规则对同一顾客在冷却天数内只执行一次。券以系统身份发出（原因"自动化：规则名"），消息经通知通道发送。
      </Typography.Text>
      <Dialog
        visible={!!form}
        header={form?.id ? '编辑规则' : '新建规则'}
        width={560}
        confirmBtn={{ content: '保存', loading: save.isPending }}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input placeholder='规则名称（最多 32 字）' maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            <Space align='center' breakLine={false}>
              <span style={{ whiteSpace: 'nowrap' }}>进入阶段</span>
              <Select style={{ width: 110 }} value={form.stage} onChange={(v) => setForm({ ...form, stage: v as Form['stage'] })} options={Object.entries(STAGE).map(([value, label]) => ({ value, label }))} />
              <Select
                style={{ width: 110 }}
                value={form.member_filter}
                onChange={(v) => setForm({ ...form, member_filter: v as Form['member_filter'] })}
                options={Object.entries(MEMBER_FILTER).map(([value, label]) => ({ value, label }))}
              />
              <span style={{ whiteSpace: 'nowrap' }}>M 至少</span>
              <InputNumber style={{ width: 90 }} min={0} max={3} value={form.min_m} onChange={(v) => setForm({ ...form, min_m: Number(v) })} />
            </Space>
            <Select
              clearable
              placeholder={can('txn.pricing.manage') ? '发券（可不选）' : '没有查看券模板的权限'}
              value={form.coupon_template_id ?? undefined}
              onChange={(v) => setForm({ ...form, coupon_template_id: (v as string) || null })}
              options={(templates.data ?? []).filter((t) => t.active || t.id === form.coupon_template_id).map((t) => ({ value: t.id, label: t.name }))}
            />
            <Input placeholder='消息（可不填，最多 60 字，不能带顾客资料）' maxlength={60} value={form.message ?? ''} onChange={(v) => setForm({ ...form, message: String(v) })} />
            <Space align='center' breakLine={false}>
              <span style={{ whiteSpace: 'nowrap' }}>冷却</span>
              <InputNumber style={{ width: 120 }} min={1} max={365} suffix='天' value={form.cooldown_days} onChange={(v) => setForm({ ...form, cooldown_days: Number(v) })} />
              {form.id && (
                <>
                  <span style={{ whiteSpace: 'nowrap' }}>启用</span>
                  <Switch value={form.active} onChange={(v) => setForm({ ...form, active: Boolean(v) })} />
                </>
              )}
            </Space>
            <Typography.Text theme='secondary'>发券和消息至少要有一个。</Typography.Text>
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
