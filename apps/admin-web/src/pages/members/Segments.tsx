import { dictLabel, dictOptions } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Card, Dialog, InputNumber, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { Truncated } from '../../components/Truncated'
import { api, unwrap, type Schemas } from '../../api'
import { useT } from '../../i18n'
import { yuan } from '../../money'
import { useSession } from '../../session'
import { fmtTime, useWrite } from '../common'

type Settings = Schemas['SegmentSettings']
type Stage = Schemas['ProfileRow']['stage']
type Segment = Schemas['ProfileRow']['segment']
type MemberFilter = 'ALL' | 'MEMBER' | 'NON_MEMBER'

/** 分群设置（配置 mbr.segments）：全部是可配置占位，改动在下次刷新时生效 */
function SettingsDialog({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['mbr-segment-settings'], queryFn: () => unwrap(api.GET('/api/v1/mbr/segment-settings')) })
  const [form, setForm] = useState<Settings>()
  useEffect(() => {
    if (data && visible) setForm(data as Settings)
  }, [data, visible])
  const save = useWrite((f: Settings) => unwrap(api.PUT('/api/v1/mbr/segment-settings', { body: f })), [['mbr-segment-settings']])
  if (!form) return null
  const num = (key: 'window_days' | 'new_days' | 'active_days' | 'lost_days', label: string) => (
    <Space align='center'>
      <span style={{ display: 'inline-block', width: 150, textAlign: 'right' }}>{label}{t('：')}</span>
      <InputNumber min={1} max={730} suffix={t('天')} value={form[key]} onChange={(v) => setForm({ ...form, [key]: Number(v) })} />
    </Space>
  )
  const pair = (key: 'r_days' | 'f_days', label: string, suffix: string) => (
    <Space align='center'>
      <span style={{ display: 'inline-block', width: 150, textAlign: 'right' }}>{label}{t('：')}</span>
      <InputNumber min={1} max={730} suffix={suffix} value={form[key]![0]} onChange={(v) => setForm({ ...form, [key]: [Number(v), form[key]![1]] })} />
      <InputNumber min={1} max={730} suffix={suffix} value={form[key]![1]} onChange={(v) => setForm({ ...form, [key]: [form[key]![0], Number(v)] })} />
    </Space>
  )
  const m = form.m_fen!
  return (
    <Dialog
      visible={visible}
      header={t('分群设置')}
      width={620}
      confirmBtn={{ content: t('保存'), loading: save.isPending }}
      onClose={onClose}
      onConfirm={() => save.mutate(form, { onSuccess: onClose })}
    >
      <Space direction='vertical'>
        {num('window_days', t('F、M 统计最近'))}
        {num('new_days', t('首次到店在最近（新客）'))}
        {num('active_days', t('最近到店在最近（活跃）'))}
        {num('lost_days', t('超过多少天算流失'))}
        {pair('r_days', t('R 3 分 / 2 分：距今不超过'), t('天'))}
        {pair('f_days', t('F 3 分 / 2 分：到店至少'), t('天'))}
        <Space align='center'>
          <span style={{ display: 'inline-block', width: 150, textAlign: 'right' }}>{t('M 3 分 / 2 分：消费至少')}{t('：')}</span>
          <InputNumber min={0.01} decimalPlaces={2} suffix={t('元')} value={m[0] / 100} onChange={(v) => setForm({ ...form, m_fen: [Math.round(Number(v) * 100), m[1]] })} />
          <InputNumber min={0.01} decimalPlaces={2} suffix={t('元')} value={m[1] / 100} onChange={(v) => setForm({ ...form, m_fen: [m[0], Math.round(Number(v) * 100)] })} />
        </Space>
        <Typography.Text theme='secondary'>
          {t('阶段：没到过店 → 未到店；首次到店在"新客"天数内 → 新客；最近到店在"活跃"天数内 → 活跃；超过"流失"天数 → 流失；其余 → 沉睡。改动在下次刷新时生效，引起的阶段变化同样会触发自动化。')}
        </Typography.Text>
      </Space>
    </Dialog>
  )
}

/** 分群（MBR-10，S13b spec §3）：画像每个营业日刷新一次，也可手动刷新 */
export function SegmentsPanel() {
  const { t } = useT()
  const { can } = useSession()
  const [stage, setStage] = useState<Stage | ''>('')
  const [segment, setSegment] = useState<Segment | ''>('')
  const [member, setMember] = useState<MemberFilter>('ALL')
  const [settings, setSettings] = useState(false)
  const summary = useQuery({ queryKey: ['mbr-segment-summary'], queryFn: () => unwrap(api.GET('/api/v1/mbr/segments/summary')) })
  const users = useQuery({
    queryKey: ['mbr-segment-users', stage, segment, member],
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/mbr/segments/users', {
          params: { query: { member, limit: 200, ...(stage ? { stage } : {}), ...(segment ? { segment } : {}) } }
        })
      )
  })
  const refresh = useWrite(() => unwrap(api.POST('/api/v1/mbr/segments/refresh')), [['mbr-segment-summary'], ['mbr-segment-users'], ['mbr-automation-runs'], ['mbr-automation-rules']], t('已刷新'))
  const s = summary.data
  const rf = new Map((s?.rf ?? []).map((c) => [`${c.r}-${c.f}`, c.users]))
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <Typography.Text>
          {s?.refreshed_at
            ? t('最近刷新：{{time}}（营业日 {{day}}），共 {{n}} 位顾客', { time: fmtTime(s.refreshed_at), day: s.business_day, n: s.total })
            : t('还没有刷新过（每个营业日自动刷新一次）')}
        </Typography.Text>
        {can('mbr.segment.manage') && (
          <>
            <Button size='small' loading={refresh.isPending} onClick={() => refresh.mutate(undefined)}>
              {t('立即刷新')}
            </Button>
            <Button size='small' variant='outline' onClick={() => setSettings(true)}>
              {t('设置')}
            </Button>
          </>
        )}
      </Space>
      <Space style={{ width: '100%' }} align='start' breakLine>
        <Card title={t('生命周期')} bordered size='small' style={{ minWidth: 260 }}>
          <Table
            rowKey='stage'
            size='small'
            data={s?.stages ?? []}
            columns={[
              { colKey: 'stage', title: t('阶段'), cell: ({ row }) => dictLabel('mbr.stage', row.stage) },
              { colKey: 'users', title: t('人数'), width: 70 },
              { colKey: 'members', title: t('其中会员'), width: 90 }
            ]}
            onRowClick={({ row }) => (setStage(row.stage), setSegment(''))}
          />
        </Card>
        <Card title={t('RFM 分组')} bordered size='small' style={{ minWidth: 220 }}>
          <Table
            rowKey='segment'
            size='small'
            data={s?.segments ?? []}
            columns={[
              { colKey: 'segment', title: t('分组'), cell: ({ row }) => dictLabel('mbr.segment', row.segment) },
              { colKey: 'users', title: t('人数'), width: 70 }
            ]}
            onRowClick={({ row }) => (setSegment(row.segment), setStage(''))}
          />
        </Card>
        <Card title={t('R × F 分布（到过店的）')} bordered size='small'>
          <table style={{ borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr>
                <th style={{ padding: '4px 10px' }} />
                {[1, 2, 3].map((f) => (
                  <th key={f} style={{ padding: '4px 10px', fontWeight: 'normal' }}>F{f}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[3, 2, 1].map((r) => (
                <tr key={r}>
                  <th style={{ padding: '4px 10px', fontWeight: 'normal' }}>R{r}</th>
                  {[1, 2, 3].map((f) => (
                    <td key={f} style={{ padding: '4px 10px', textAlign: 'right', border: '1px solid var(--td-component-stroke)' }}>
                      {rf.get(`${r}-${f}`) ?? 0}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </Space>
      <Space align='center'>
        <Select
          style={{ width: 140 }}
          value={stage}
          onChange={(v) => setStage((v ?? '') as Stage | '')}
          options={[{ label: t('全部阶段'), value: '' }, ...dictOptions('mbr.stage')]}
        />
        <Select
          style={{ width: 140 }}
          value={segment}
          onChange={(v) => setSegment((v ?? '') as Segment | '')}
          options={[{ label: t('全部分组'), value: '' }, ...dictOptions('mbr.segment').filter((x) => x.value !== 'NONE')]}
        />
        <Select
          style={{ width: 120 }}
          value={member}
          onChange={(v) => setMember(v as MemberFilter)}
          options={dictOptions('mbr.member_filter')}
        />
        <Typography.Text theme='secondary'>{t('按消费从高到低，最多显示 200 人')}</Typography.Text>
        <Truncated count={users.data?.length ?? 0} max={200} />
      </Space>
      <Table
        rowKey='user_id'
        size='small'
        data={users.data ?? []}
        empty={users.error ? t('没有读出来') : t('没有符合条件的顾客')}
        pagination={{ defaultPageSize: 20, total: users.data?.length ?? 0 }}
        columns={[
          {
            colKey: 'user',
            title: t('顾客'),
            width: 160,
            cell: ({ row }) => (
              <Space size={4}>
                {row.nickname || row.user_code}
                {row.is_member && (
                  <Tag size='small' theme='primary' variant='light'>
                    {t('会员')}
                  </Tag>
                )}
              </Space>
            )
          },
          { colKey: 'user_code', title: t('编号', { ctx: 'customer' }), width: 100 },
          { colKey: 'stage', title: t('阶段'), width: 90, cell: ({ row }) => t('{{stage}}（{{day}} 起）', { stage: dictLabel('mbr.stage', row.stage), day: row.stage_since }) },
          { colKey: 'segment', title: t('分组'), width: 90, cell: ({ row }) => dictLabel('mbr.segment', row.segment) },
          { colKey: 'rfm', title: 'R / F / M', width: 90, cell: ({ row }) => `${row.r} / ${row.f} / ${row.m}` },
          { colKey: 'last_visit_day', title: t('最近到店'), width: 110, cell: ({ row }) => row.last_visit_day ?? '—' },
          { colKey: 'visit_days', title: t('到店天数'), width: 90 },
          { colKey: 'spend_fen', title: t('消费'), width: 100, cell: ({ row }) => yuan(row.spend_fen) }
        ]}
      />
      <Typography.Text theme='secondary'>
        {t('到店天数、消费按设置里的统计天数计算；消费是本人付款的已确认支付，不含储值充值和押金，退款不扣减。顾客看不到自己的分群。')}
      </Typography.Text>
      <SettingsDialog visible={settings} onClose={() => setSettings(false)} />
    </Space>
  )
}
