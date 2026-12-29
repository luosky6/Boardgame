import { shanghaiYmd } from '@boardgame/i18n'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, DatePicker, Dialog, Input, Popup, Select, Space, Switch, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { Qr } from '../../components/Qr'
import { useT } from '../../i18n'
import { useWrite } from '../common'
import { useRecentDays } from '../../businessDay'
import { LimitedRangePicker } from '../../components/LimitedRangePicker'
import { useChannelKeepDays, useReportMaxDays } from '../../limits'

type Campaign = Schemas['CampaignOut']
type Channel = Schemas['ChannelOut']
type Ratio = Schemas['Ratio']

const pct = (r: Ratio) => (r.value == null ? '—' : `${(r.value * 100).toFixed(1)}%`)

interface CampaignForm {
  id?: string
  version?: number
  name: string
  starts_on: string
  ends_on: string
  note: string
}

function Campaigns({ data }: { data: Campaign[] }) {
  const { t } = useT()
  const [form, setForm] = useState<CampaignForm>()
  const save = useWrite(
    async (f: CampaignForm) => {
      const body = { name: f.name, starts_on: f.starts_on, ends_on: f.ends_on || null, note: f.note || null }
      return f.id
        ? unwrap(api.PUT('/api/v1/dat/campaigns/{campaign_id}', { params: { path: { campaign_id: f.id } }, body: { ...body, version: f.version! } }))
        : unwrap(api.POST('/api/v1/dat/campaigns', { body }))
    },
    [['dat-campaigns'], ['dat-channels'], ['dat-channel-report']]
  )
  return (
    <Card
      title={t('营销活动')}
      bordered
      size='small'
      actions={<Button size='small' onClick={() => setForm({ name: '', starts_on: shanghaiYmd(Date.now()), ends_on: '', note: '' })}>{t('新建活动')}</Button>}
    >
      <Table
        rowKey='id'
        size='small'
        data={data}
        empty={t('还没有活动；渠道可以不属于任何活动')}
        columns={[
          { colKey: 'name', title: t('活动'), width: 180 },
          { colKey: 'period', title: t('时间'), width: 220, cell: ({ row }) => `${row.starts_on} ~ ${row.ends_on ?? t('不限')}` },
          { colKey: 'note', title: t('说明'), cell: ({ row }) => row.note || '—' },
          {
            colKey: 'op',
            title: t('操作'),
            width: 80,
            cell: ({ row }) => (
              <Button variant='text' theme='primary' onClick={() => setForm({ id: row.id, version: row.version, name: row.name, starts_on: row.starts_on, ends_on: row.ends_on ?? '', note: row.note ?? '' })}>
                {t('编辑')}
              </Button>
            )
          }
        ]}
      />
      <Dialog
        visible={!!form}
        header={form?.id ? t('编辑活动') : t('新建活动')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input placeholder={t('活动名称（最多 32 字）')} maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            <Space align='center' breakLine={false}>
              <span style={{ whiteSpace: 'nowrap' }}>{t('开始')}</span>
              <DatePicker value={form.starts_on} onChange={(v) => setForm({ ...form, starts_on: String(v) })} />
              <span style={{ whiteSpace: 'nowrap' }}>{t('结束')}</span>
              <DatePicker clearable value={form.ends_on} onChange={(v) => setForm({ ...form, ends_on: v ? String(v) : '' })} />
            </Space>
            <Input placeholder={t('说明（可不填，最多 200 字）')} maxlength={200} value={form.note} onChange={(v) => setForm({ ...form, note: String(v) })} />
          </Space>
        )}
      </Dialog>
    </Card>
  )
}

interface ChannelForm {
  id?: string
  version?: number
  code: string
  name: string
  campaign_id: string
  active: boolean
}

function Channels({ data, campaigns }: { data: Channel[]; campaigns: Campaign[] }) {
  const { t } = useT()
  const keepDays = useChannelKeepDays()
  const [form, setForm] = useState<ChannelForm>()
  const save = useWrite(
    async (f: ChannelForm) => {
      const campaign_id = f.campaign_id || null
      return f.id
        ? unwrap(
            api.PUT('/api/v1/dat/channels/{channel_id}', {
              params: { path: { channel_id: f.id } },
              body: { name: f.name, campaign_id, active: f.active, version: f.version! }
            })
          )
        : unwrap(api.POST('/api/v1/dat/channels', { body: { code: f.code.trim(), name: f.name, campaign_id } }))
    },
    [['dat-channels'], ['dat-channel-report']]
  )
  const options = [{ label: t('不属于活动'), value: '' }, ...campaigns.map((c) => ({ label: c.name, value: c.id }))]
  return (
    <Card
      title={t('渠道')}
      bordered
      size='small'
      actions={<Button size='small' onClick={() => setForm({ code: '', name: '', campaign_id: '', active: true })}>{t('新建渠道')}</Button>}
    >
      <Table
        rowKey='id'
        size='small'
        data={data}
        empty={t('还没有渠道')}
        columns={[
          { colKey: 'code', title: t('编号'), width: 130 },
          {
            colKey: 'name',
            title: t('名称'),
            width: 160,
            cell: ({ row }) => (
              <Space size={4}>
                {row.name}
                {!row.active && <Tag size='small'>{t('已停用')}</Tag>}
              </Space>
            )
          },
          { colKey: 'campaign_name', title: t('活动'), width: 140, cell: ({ row }) => row.campaign_name ?? '—' },
          {
            colKey: 'url',
            title: t('链接 / 二维码'),
            cell: ({ row }) => (
              <Space align='center' size={4}>
                <Typography.Text copyable style={{ wordBreak: 'break-all' }}>
                  {row.url}
                </Typography.Text>
                <Popup trigger='click' placement='left' content={<div style={{ padding: 8 }}><Qr text={row.url} /></div>}>
                  <Button variant='text' theme='primary'>{t('二维码')}</Button>
                </Popup>
              </Space>
            )
          },
          {
            colKey: 'op',
            title: t('操作'),
            width: 80,
            cell: ({ row }) => (
              <Button
                variant='text'
                theme='primary'
                onClick={() => setForm({ id: row.id, version: row.version, code: row.code, name: row.name, campaign_id: row.campaign_id ?? '', active: row.active })}
              >
                {t('编辑')}
              </Button>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        {keepDays
          ? t('顾客通过链接或二维码进入小程序时记下渠道编号（{{count}} 天内有效），第一次登录建账户时记为来源；老用户不改来源。停用的渠道不再记来源，链接照常能打开。正式小程序的渠道参数见交接文档。', { count: keepDays })
          : t('顾客通过链接或二维码进入小程序时记下渠道编号，第一次登录建账户时记为来源；老用户不改来源。停用的渠道不再记来源，链接照常能打开。正式小程序的渠道参数见交接文档。')}
      </Typography.Text>
      <Dialog
        visible={!!form}
        header={form?.id ? t('编辑渠道') : t('新建渠道')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onClose={() => setForm(undefined)}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input
              disabled={!!form.id}
              placeholder={t('编号：2~32 位小写字母、数字或横线，建好后不能改')}
              value={form.code}
              onChange={(v) => setForm({ ...form, code: String(v).toLowerCase() })}
            />
            <Input placeholder={t('名称（最多 32 字）')} maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            <Select options={options} value={form.campaign_id} onChange={(v) => setForm({ ...form, campaign_id: String(v ?? '') })} />
            {form.id && (
              <Space align='center'>
                {t('启用')}
                <Switch value={form.active} onChange={(v) => setForm({ ...form, active: Boolean(v) })} />
              </Space>
            )}
          </Space>
        )}
      </Dialog>
    </Card>
  )
}

function Report({ campaigns }: { campaigns: Campaign[] }) {
  const { t } = useT()
  const maxDays = useReportMaxDays()
  const [range, setRange] = useRecentDays(30)
  const [campaign, setCampaign] = useState('')
  const { data, error } = useQuery({
    queryKey: ['dat-channel-report', range, campaign],
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/dat/channel-report', {
          params: { query: { start: range[0], end: range[1], ...(campaign ? { campaign_id: campaign } : {}) } }
        })
      )
  })
  return (
    <Card title={t('渠道报表')} bordered size='small'>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space align='center'>
          <LimitedRangePicker value={range} onChange={setRange} maxDays={maxDays} />
          <Select
            style={{ width: 200 }}
            options={[{ label: t('全部活动'), value: '' }, ...campaigns.map((c) => ({ label: c.name, value: c.id }))]}
            value={campaign}
            onChange={(v) => setCampaign(String(v ?? ''))}
          />
          {data && (
            <Typography.Text>
              {t('新用户共 {{total}} 个，其中没有来源 {{none}} 个', { total: data.total_new_users, none: data.unattributed_new_users })}
            </Typography.Text>
          )}
          {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
        </Space>
        <Table
          rowKey='channel_id'
          size='small'
          data={data?.rows ?? []}
          columns={[
            { colKey: 'code', title: t('编号'), width: 130 },
            { colKey: 'name', title: t('名称'), width: 160 },
            { colKey: 'opens', title: t('打开次数'), width: 100 },
            { colKey: 'new_users', title: t('新用户'), width: 100 },
            { colKey: 'arrived', title: t('其中到过店'), width: 110 },
            { colKey: 'arrival_rate', title: t('到店率'), width: 100, cell: ({ row }) => pct(row.arrival_rate) }
          ]}
        />
        <Typography.Text theme='secondary'>
          {t('打开次数来自埋点，按设备不去重；新用户按建账户时间落在区间内统计；到过店指至今被绑定到过座位（不限区间）。')}
        </Typography.Text>
      </Space>
    </Card>
  )
}

/** 获客渠道与营销活动（DAT-03，S13a spec §4）。需要 dat.channel.manage 才能新建和修改。 */
export function ChannelsPage() {
  const campaigns = useQuery({ queryKey: ['dat-campaigns'], queryFn: () => unwrap(api.GET('/api/v1/dat/campaigns')) })
  const channels = useQuery({ queryKey: ['dat-channels'], queryFn: () => unwrap(api.GET('/api/v1/dat/channels')) })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Report campaigns={campaigns.data ?? []} />
      <Channels data={channels.data ?? []} campaigns={campaigns.data ?? []} />
      <Campaigns data={campaigns.data ?? []} />
    </Space>
  )
}
