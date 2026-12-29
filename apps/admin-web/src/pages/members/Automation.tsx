import { dictLabel, dictOptions } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Dialog, Input, InputNumber, Select, Space, Switch, Table, Tag, Typography } from 'tdesign-react'
import { Truncated } from '../../components/Truncated'
import { api, unwrap, type Schemas } from '../../api'
import { useT } from '../../i18n'
import { runSkipReason } from '../../reasons'
import { useSession } from '../../session'
import { fmtTime, useWrite } from '../common'

type Rule = Schemas['AutomationRuleOut']
type Form = Schemas['AutomationRuleIn'] & { id?: string; version?: number; active?: boolean }

const EMPTY: Form = { name: '', stage: 'NEW', member_filter: 'ALL', min_m: 0, coupon_template_id: null, message: null, cooldown_days: 90 }

/** 自动化运营（MBR-09，S13b spec §4）：顾客进入某阶段时发券、发消息；新规则不补发 */
export function AutomationPanel() {
  const { t } = useT()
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
  const tplName = new Map((templates.data ?? []).map((tp) => [tp.id, tp.name]))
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
          {t('新建规则')}
        </Button>
      )}
      <Table
        rowKey='id'
        size='small'
        data={rules.data ?? []}
        empty={t('还没有规则')}
        columns={[
          {
            colKey: 'name',
            title: t('规则'),
            width: 160,
            cell: ({ row }) => (
              <Space size={4}>
                {row.name}
                {!row.active && <Tag size='small'>{t('已停用')}</Tag>}
              </Space>
            )
          },
          {
            colKey: 'when',
            title: t('条件'),
            width: 220,
            cell: ({ row }) =>
              `${t('进入「{{stage}}」', { stage: dictLabel('mbr.stage', row.stage) })} · ${dictLabel('mbr.member_filter', row.member_filter)}${row.min_m ? ` · M ≥ ${row.min_m}` : ''}`
          },
          {
            colKey: 'action',
            title: t('动作'),
            cell: ({ row }) =>
              [row.coupon_template_id && t('发券：{{name}}', { name: tplName.get(row.coupon_template_id) ?? t('券模板') }), row.message && t('消息：{{message}}', { message: row.message })].filter(Boolean).join(t('；'))
          },
          { colKey: 'cooldown_days', title: t('冷却'), width: 80, cell: ({ row }) => t('{{n}} 天', { n: row.cooldown_days }) },
          { colKey: 'audience', title: t('当前该阶段人数'), width: 120 },
          {
            colKey: 'op',
            title: t('操作'),
            width: 130,
            cell: ({ row }) => (
              <Space size={4}>
                <Button variant='text' theme='primary' onClick={() => setRuleFilter(row.id)}>
                  {t('记录')}
                </Button>
                {can('mbr.segment.manage') && (
                  <Button variant='text' theme='primary' onClick={() => edit(row)}>
                    {t('编辑')}
                  </Button>
                )}
              </Space>
            )
          }
        ]}
      />
      <Space align='center'>
        <Typography.Title level='h6' style={{ margin: 0 }}>
          {t('执行记录')}
          {ruleFilter ? t('（{{name}}）', { name: rules.data?.find((r) => r.id === ruleFilter)?.name ?? '' }) : t('（最近 100 条）')}
        </Typography.Title>
        {ruleFilter && (
          <Button size='small' variant='text' onClick={() => setRuleFilter('')}>
            {t('看全部')}
          </Button>
        )}
      </Space>
      <Truncated count={runs.data?.length ?? 0} max={100} />
      <Table
        rowKey='id'
        size='small'
        data={runs.data ?? []}
        empty={t('还没有执行过')}
        columns={[
          { colKey: 'created_at', title: t('时间'), width: 170, cell: ({ row }) => fmtTime(row.created_at) },
          { colKey: 'rule_name', title: t('规则'), width: 140 },
          { colKey: 'user_code', title: t('顾客'), width: 100, cell: ({ row }) => row.user_code ?? '—' },
          { colKey: 'stage', title: t('进入阶段'), width: 90, cell: ({ row }) => dictLabel('mbr.stage', row.stage) },
          {
            colKey: 'status',
            title: t('结果'),
            cell: ({ row }) =>
              row.status === 'DONE' ? (
                [row.coupon_id && t('已发券'), row.notified && t('已发消息')].filter(Boolean).join(t('、')) || t('完成')
              ) : (
                <Typography.Text theme='warning'>{t('跳过：{{reason}}', { reason: runSkipReason(row) })}</Typography.Text>
              )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        {t('画像每个营业日刷新一次；刷新时顾客进入某阶段，就执行对应的启用规则。门店第一次刷新只建基线，新规则不补发；同一规则对同一顾客在冷却天数内只执行一次。券以系统身份发出（原因"自动化：规则名"），消息经通知通道发送。')}
      </Typography.Text>
      <Dialog
        visible={!!form}
        header={form?.id ? t('编辑规则') : t('新建规则')}
        width={560}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input placeholder={t('规则名称（最多 32 字）')} maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            <Space align='center' breakLine={false}>
              <span style={{ whiteSpace: 'nowrap' }}>{t('进入阶段')}</span>
              <Select style={{ width: 110 }} value={form.stage} onChange={(v) => setForm({ ...form, stage: v as Form['stage'] })} options={dictOptions('mbr.stage')} />
              <Select
                style={{ width: 110 }}
                value={form.member_filter}
                onChange={(v) => setForm({ ...form, member_filter: v as Form['member_filter'] })}
                options={dictOptions('mbr.member_filter')}
              />
              <span style={{ whiteSpace: 'nowrap' }}>{t('M 至少')}</span>
              <InputNumber style={{ width: 90 }} min={0} max={3} value={form.min_m} onChange={(v) => setForm({ ...form, min_m: Number(v) })} />
            </Space>
            <Select
              clearable
              placeholder={can('txn.pricing.manage') ? t('发券（可不选）') : t('没有查看券模板的权限')}
              value={form.coupon_template_id ?? undefined}
              onChange={(v) => setForm({ ...form, coupon_template_id: (v as string) || null })}
              options={(templates.data ?? []).filter((tp) => tp.active || tp.id === form.coupon_template_id).map((tp) => ({ value: tp.id, label: tp.name }))}
            />
            <Input placeholder={t('消息（可不填，最多 60 字，不能带顾客资料）')} maxlength={60} value={form.message ?? ''} onChange={(v) => setForm({ ...form, message: String(v) })} />
            <Space align='center' breakLine={false}>
              <span style={{ whiteSpace: 'nowrap' }}>{t('冷却')}</span>
              <InputNumber style={{ width: 120 }} min={1} max={365} suffix={t('天')} value={form.cooldown_days} onChange={(v) => setForm({ ...form, cooldown_days: Number(v) })} />
              {form.id && (
                <>
                  <span style={{ whiteSpace: 'nowrap' }}>{t('启用')}</span>
                  <Switch value={form.active} onChange={(v) => setForm({ ...form, active: Boolean(v) })} />
                </>
              )}
            </Space>
            <Typography.Text theme='secondary'>{t('发券和消息至少要有一个。')}</Typography.Text>
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
