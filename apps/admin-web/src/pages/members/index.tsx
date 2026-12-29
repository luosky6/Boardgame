import { DictTag } from '../../dicts'
import { dictLabel } from '@boardgame/labels'
import { CrumbTabs } from '../../components/CrumbTabs'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, Dialog, MessagePlugin, Tabs, Input, Select, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { tt, useT } from '../../i18n'
import { useSession } from '../../session'
import { yuan, yuanToFen } from '../../money'
import { benefitSummary } from '../rules/Members'
import { useSafeWrite } from '../../pending'
import { fmtTime, useWrite } from '../common'
import { AutomationPanel } from './Automation'
import { UserPoints } from './Points'
import { SegmentsPanel } from './Segments'

type Membership = Schemas['MembershipOut']

/** 查找（S5b spec §3、§4.4、§4.7）：按用户编号查会员卡、储值与流水、学生资格、欠款；停用 / 恢复、储值调整。 */
function MemberLookup() {
  const { t } = useT()
  const { can } = useSession()
  const [input, setInput] = useState('')
  const [code, setCode] = useState('')
  const [statusOf, setStatusOf] = useState<{ m: Membership; to: 'suspend' | 'resume' }>()
  const [adjusting, setAdjusting] = useState(false)
  const [reason, setReason] = useState('')
  const [bucket, setBucket] = useState<'PRINCIPAL' | 'BONUS'>('PRINCIPAL')
  const [sign, setSign] = useState<1 | -1>(1)
  const [amount, setAmount] = useState('')

  const { data: panel, error } = useQuery({
    queryKey: ['mbr-user', code],
    enabled: !!code,
    retry: false,
    queryFn: () => unwrap(api.GET('/api/v1/mbr/admin/users/{user_code}', { params: { path: { user_code: code } } }))
  })
  const uid = panel?.user_id
  const { data: ledger = [] } = useQuery({
    queryKey: ['mbr-ledger', uid],
    enabled: !!uid,
    queryFn: () => unwrap(api.GET('/api/v1/mbr/admin/users/{user_id}/ledger', { params: { path: { user_id: uid! } } }))
  })
  const { data: debts } = useQuery({
    queryKey: ['user-debts', uid],
    enabled: !!uid && can('txn.finance.view'),
    queryFn: () => unwrap(api.GET('/api/v1/txn/users/{user_id}/debts', { params: { path: { user_id: uid! } } }))
  })

  const changeStatus = useWrite(
    (v: { id: string; to: 'suspend' | 'resume'; reason: string }) =>
      v.to === 'suspend'
        ? unwrap(
            api.POST('/api/v1/mbr/admin/memberships/{membership_id}/suspend', {
              params: { path: { membership_id: v.id } },
              body: { reason: v.reason }
            })
          )
        : unwrap(
            api.POST('/api/v1/mbr/admin/memberships/{membership_id}/resume', {
              params: { path: { membership_id: v.id } },
              body: { reason: v.reason }
            })
          ),
    [['mbr-user']]
  )
  const adjust = useSafeWrite<Schemas['WalletAdjustIn'], Schemas['WalletOut']>({
    op: `wallet:${uid}`,
    send: (body, key) =>
      unwrap(api.POST('/api/v1/mbr/admin/users/{user_id}/wallet-adjust', { params: { path: { user_id: uid! } }, body, headers: { 'Idempotency-Key': key } })),
    text: (b) => `${t('调整储值')} ${b.bucket === 'BONUS' ? t('赠送', { ctx: 'wallet' }) : t('本金')} ${b.amount_fen > 0 ? '+' : ''}${yuan(b.amount_fen)}`,
    current: async () => {
      const { wallet: w } = await unwrap(api.GET('/api/v1/mbr/admin/users/{user_code}', { params: { path: { user_code: code } } }))
      return t('后台现在的储值：本金 {{principal}}，赠送 {{bonus}}。', { principal: yuan(w.principal_fen), bonus: yuan(w.bonus_fen) })
    },
    invalidate: [['mbr-user'], ['mbr-ledger']],
    done: () => t('已调整')
  })
  const submitAdjust = () => {
    const fen = yuanToFen(amount)
    if (!uid || !fen) return void MessagePlugin.error(t('请输入金额'))
    if (!reason.trim()) return void MessagePlugin.error(t('请填写原因'))
    void adjust.submit({ bucket, amount_fen: sign * fen, reason: reason.trim() }, () => setAdjusting(false))
  }

  return (
    <div style={{ paddingTop: 16 }}>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space>
          <Input placeholder={t('用户编号，例如 U000001')} value={input} onChange={(v) => setInput(String(v))} onEnter={() => setCode(input.trim())} />
          <Button onClick={() => setCode(input.trim())}>{t('查询')}</Button>
        </Space>
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
        {panel && (
          <>
            <Typography.Title level='h5'>
              {panel.nickname || t('（未填昵称）')} · {panel.user_code}
            </Typography.Title>
            <Space>
              <span>
                {t('储值 {{total}}（本金 {{principal}}，赠送 {{bonus}}）', { total: yuan(panel.wallet.total_fen), principal: yuan(panel.wallet.principal_fen), bonus: yuan(panel.wallet.bonus_fen) })}
              </span>
              {can('mbr.wallet.adjust') && (
                <Button size='small' variant='outline' onClick={() => (setAdjusting(true), setReason(''), setAmount(''))}>
                  {t('调整储值')}
                </Button>
              )}
              <span>
                {t('学生资格：')}
                {panel.student.valid ? t('有效至 {{day}}', { day: panel.student.valid_to }) : panel.student.valid_to ? t('已过期（{{day}}）', { day: panel.student.valid_to }) : t('未核验')}
              </span>
              {debts && <span>{t('欠款：')}{debts.orders.length ? yuan(debts.total_due_fen) : t('无')}</span>}
            </Space>
            <Typography.Title level='h6'>{t('会员卡（含已到期）')}</Typography.Title>
            <Table
              rowKey='id'
              size='small'
              data={panel.memberships}
              columns={[
                { colKey: 'product_name', title: t('产品'), width: 140 },
                {
                  colKey: 'state',
                  title: t('状态'),
                  width: 110,
                  cell: ({ row }) => <DictTag type='mbr.membership_state' value={row.state} />
                },
                { colKey: 'range', title: t('有效期'), width: 200, cell: ({ row }) => `${row.valid_from_day} ~ ${row.valid_to_day}` },
                { colKey: 'benefit', title: t('权益（购买时的版本）'), ellipsis: true, cell: ({ row }) => benefitSummary(row.benefit) },
                { colKey: 'suspended_reason', title: t('停用原因'), width: 140 },
                {
                  colKey: 'op',
                  title: t('操作'),
                  width: 90,
                  cell: ({ row }) =>
                    can('mbr.product.manage') && row.status !== 'REFUNDED' ? (
                      <Button
                        variant='text'
                        theme={row.status === 'ACTIVE' ? 'danger' : 'primary'}
                        onClick={() => (setStatusOf({ m: row, to: row.status === 'ACTIVE' ? 'suspend' : 'resume' }), setReason(''))}
                      >
                        {row.status === 'ACTIVE' ? t('停用') : t('恢复')}
                      </Button>
                    ) : null
                }
              ]}
            />
            <Typography.Title level='h6'>{t('储值流水')}</Typography.Title>
            <Table
              rowKey='id'
              size='small'
              data={ledger}
              columns={[
                { colKey: 'created_at', title: t('时间'), width: 170, cell: ({ row }) => fmtTime(row.created_at) },
                { colKey: 'type', title: t('类型'), width: 80, cell: ({ row }) => dictLabel('mbr.wallet_type', row.type) },
                { colKey: 'bucket', title: t('账户'), width: 70, cell: ({ row }) => (row.bucket === 'BONUS' ? t('赠送', { ctx: 'wallet' }) : t('本金')) },
                { colKey: 'amount_fen', title: t('金额'), width: 100, cell: ({ row }) => yuan(row.amount_fen) },
                { colKey: 'balance_after_fen', title: t('该账户余额'), width: 110, cell: ({ row }) => yuan(row.balance_after_fen) },
                { colKey: 'reason', title: t('原因 / 关联'), ellipsis: true, cell: ({ row }) => (row.reason != null ? tt(row.reason) : (row.ref_type ?? '')) }
              ]}
            />
            {uid && can('mbr.points.adjust') && <UserPoints uid={uid} />}
          </>
        )}
      </Space>

      <Dialog
        visible={!!statusOf}
        header={statusOf?.to === 'suspend' ? t('停用会员卡') : t('恢复会员卡')}
        confirmBtn={{ content: t('确认'), loading: changeStatus.isPending }}
        onConfirm={() =>
          statusOf &&
          (reason.trim()
            ? changeStatus.mutate({ id: statusOf.m.id, to: statusOf.to, reason: reason.trim() }, { onSuccess: () => setStatusOf(undefined) })
            : undefined)
        }
        onClose={() => setStatusOf(undefined)}
      >
        <Space direction='vertical' style={{ width: '100%' }}>
          <Typography.Text theme='secondary'>
            {statusOf?.to === 'suspend' ? t('停用期间不能用于计费，有效期不顺延。') : t('恢复后即可用于计费；停用期间的天数不补。')}
          </Typography.Text>
          <Input placeholder={t('原因（必填）')} value={reason} onChange={(v) => setReason(String(v))} />
        </Space>
      </Dialog>

      <Dialog
        visible={adjusting}
        header={t('调整储值（冲正）')}
        confirmBtn={{ content: t('确认调整'), loading: adjust.busy, disabled: !!adjust.notice }}
        onConfirm={submitAdjust}
        onClose={() => setAdjusting(false)}
      >
        {adjust.notice ?? <Space direction='vertical' style={{ width: '100%' }}>
          <Space>
            <Select
              style={{ width: 100 }}
              value={sign}
              onChange={(v) => setSign(v as 1 | -1)}
              options={[
                { value: 1, label: t('增加') },
                { value: -1, label: t('扣减') }
              ]}
            />
            <Select
              style={{ width: 100 }}
              value={bucket}
              onChange={(v) => setBucket(v as typeof bucket)}
              options={[
                { value: 'PRINCIPAL', label: t('本金') },
                { value: 'BONUS', label: t('赠送', { ctx: 'wallet' }) }
              ]}
            />
            <Input style={{ width: 140 }} suffix={t('元')} value={amount} onChange={(v) => setAmount(String(v))} />
          </Space>
          <Input placeholder={t('原因（必填，会记入审计）')} value={reason} onChange={(v) => setReason(String(v))} />
          <Typography.Text theme='secondary'>{t('流水只追加不修改；调整后余额不能小于 0。')}</Typography.Text>
        </Space>}
      </Dialog>
    </div>
  )
}

/** M-07 用户与会员：查找（S5b）；分群、自动化运营（S13b，需要 mbr.segment.view）。 */
export function MembersPage() {
  const { t } = useT()
  const { can } = useSession()
  return (
    <Card title={t('用户与会员')}>
      <CrumbTabs defaultValue='lookup'>
        <Tabs.TabPanel value='lookup' label={t('查找')}>
          <MemberLookup />
        </Tabs.TabPanel>
        {can('mbr.segment.view') && (
          <Tabs.TabPanel value='segments' label={t('分群')} destroyOnHide>
            <SegmentsPanel />
          </Tabs.TabPanel>
        )}
        {can('mbr.segment.view') && (
          <Tabs.TabPanel value='automation' label={t('自动化')} destroyOnHide>
            <AutomationPanel />
          </Tabs.TabPanel>
        )}
      </CrumbTabs>
    </Card>
  )
}
