import { CrumbTabs } from '../../components/CrumbTabs'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, Dialog, Tabs, Input, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useSession } from '../../session'
import { yuan, yuanToFen } from '../../money'
import { benefitSummary } from '../rules/Members'
import { fmtTime, useWrite } from '../common'
import { AutomationPanel } from './Automation'
import { UserPoints } from './Points'
import { SegmentsPanel } from './Segments'

type Membership = Schemas['MembershipOut']

const STATE: Record<string, { text: string; theme: 'success' | 'default' | 'warning' | 'danger' }> = {
  VALID: { text: '有效', theme: 'success' },
  NOT_STARTED: { text: '未开始', theme: 'warning' },
  EXPIRED: { text: '已到期', theme: 'default' },
  SUSPENDED: { text: '已停用', theme: 'danger' },
  REFUNDED: { text: '已退款', theme: 'default' }
}
const LEDGER: Record<string, string> = { TOPUP: '充值', BONUS: '赠送', SPEND: '消费', REFUND: '退款', REVERSAL: '调整' }

/** 查找（S5b spec §3、§4.4、§4.7）：按用户编号查会员卡、储值与流水、学生资格、欠款；停用 / 恢复、储值调整。 */
function MemberLookup() {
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
  const adjust = useWrite(
    async () => {
      const fen = yuanToFen(amount)
      if (!fen) throw new Error('请输入金额')
      if (!reason.trim()) throw new Error('请填写原因')
      return unwrap(
        api.POST('/api/v1/mbr/admin/users/{user_id}/wallet-adjust', {
          params: { path: { user_id: uid! } },
          body: { bucket, amount_fen: sign * fen, reason: reason.trim() }
        })
      )
    },
    [['mbr-user'], ['mbr-ledger']],
    '已调整'
  )

  return (
    <div style={{ paddingTop: 16 }}>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space>
          <Input placeholder='用户编号，例如 U000001' value={input} onChange={(v) => setInput(String(v))} onEnter={() => setCode(input.trim())} />
          <Button onClick={() => setCode(input.trim())}>查询</Button>
        </Space>
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
        {panel && (
          <>
            <Typography.Title level='h5'>
              {panel.nickname || '（未填昵称）'} · {panel.user_code}
            </Typography.Title>
            <Space>
              <span>
                储值 {yuan(panel.wallet.total_fen)}（本金 {yuan(panel.wallet.principal_fen)}，赠送 {yuan(panel.wallet.bonus_fen)}）
              </span>
              {can('mbr.wallet.adjust') && (
                <Button size='small' variant='outline' onClick={() => (setAdjusting(true), setReason(''), setAmount(''))}>
                  调整储值
                </Button>
              )}
              <span>
                学生资格：{panel.student.valid ? `有效至 ${panel.student.valid_to}` : panel.student.valid_to ? `已过期（${panel.student.valid_to}）` : '未核验'}
              </span>
              {debts && <span>欠款：{debts.orders.length ? yuan(debts.total_due_fen) : '无'}</span>}
            </Space>
            <Typography.Title level='h6'>会员卡（含已到期）</Typography.Title>
            <Table
              rowKey='id'
              size='small'
              data={panel.memberships}
              columns={[
                { colKey: 'product_name', title: '产品', width: 140 },
                {
                  colKey: 'state',
                  title: '状态',
                  width: 90,
                  cell: ({ row }) => <Tag theme={STATE[row.state]?.theme}>{STATE[row.state]?.text ?? row.state}</Tag>
                },
                { colKey: 'range', title: '有效期', width: 200, cell: ({ row }) => `${row.valid_from_day} ~ ${row.valid_to_day}` },
                { colKey: 'benefit', title: '权益（购买时的版本）', ellipsis: true, cell: ({ row }) => benefitSummary(row.benefit) },
                { colKey: 'suspended_reason', title: '停用原因', width: 140 },
                {
                  colKey: 'op',
                  title: '操作',
                  width: 90,
                  cell: ({ row }) =>
                    can('mbr.product.manage') && row.status !== 'REFUNDED' ? (
                      <Button
                        variant='text'
                        theme={row.status === 'ACTIVE' ? 'danger' : 'primary'}
                        onClick={() => (setStatusOf({ m: row, to: row.status === 'ACTIVE' ? 'suspend' : 'resume' }), setReason(''))}
                      >
                        {row.status === 'ACTIVE' ? '停用' : '恢复'}
                      </Button>
                    ) : null
                }
              ]}
            />
            <Typography.Title level='h6'>储值流水</Typography.Title>
            <Table
              rowKey='id'
              size='small'
              data={ledger}
              columns={[
                { colKey: 'created_at', title: '时间', width: 170, cell: ({ row }) => fmtTime(row.created_at) },
                { colKey: 'type', title: '类型', width: 80, cell: ({ row }) => LEDGER[row.type] ?? row.type },
                { colKey: 'bucket', title: '账户', width: 70, cell: ({ row }) => (row.bucket === 'BONUS' ? '赠送' : '本金') },
                { colKey: 'amount_fen', title: '金额', width: 100, cell: ({ row }) => yuan(row.amount_fen) },
                { colKey: 'balance_after_fen', title: '该账户余额', width: 110, cell: ({ row }) => yuan(row.balance_after_fen) },
                { colKey: 'reason', title: '原因 / 关联', ellipsis: true, cell: ({ row }) => row.reason ?? row.ref_type ?? '' }
              ]}
            />
            {uid && can('mbr.points.adjust') && <UserPoints uid={uid} />}
          </>
        )}
      </Space>

      <Dialog
        visible={!!statusOf}
        header={statusOf?.to === 'suspend' ? '停用会员卡' : '恢复会员卡'}
        confirmBtn={{ content: '确认', loading: changeStatus.isPending }}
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
            {statusOf?.to === 'suspend' ? '停用期间不能用于计费，有效期不顺延。' : '恢复后即可用于计费；停用期间的天数不补。'}
          </Typography.Text>
          <Input placeholder='原因（必填）' value={reason} onChange={(v) => setReason(String(v))} />
        </Space>
      </Dialog>

      <Dialog
        visible={adjusting}
        header='调整储值（冲正）'
        confirmBtn={{ content: '确认调整', loading: adjust.isPending }}
        onConfirm={() => adjust.mutate(undefined, { onSuccess: () => setAdjusting(false) })}
        onClose={() => setAdjusting(false)}
      >
        <Space direction='vertical' style={{ width: '100%' }}>
          <Space>
            <Select
              style={{ width: 100 }}
              value={sign}
              onChange={(v) => setSign(v as 1 | -1)}
              options={[
                { value: 1, label: '增加' },
                { value: -1, label: '扣减' }
              ]}
            />
            <Select
              style={{ width: 100 }}
              value={bucket}
              onChange={(v) => setBucket(v as typeof bucket)}
              options={[
                { value: 'PRINCIPAL', label: '本金' },
                { value: 'BONUS', label: '赠送' }
              ]}
            />
            <Input style={{ width: 140 }} suffix='元' value={amount} onChange={(v) => setAmount(String(v))} />
          </Space>
          <Input placeholder='原因（必填，会记入审计）' value={reason} onChange={(v) => setReason(String(v))} />
          <Typography.Text theme='secondary'>流水只追加不修改；调整后余额不能小于 0。</Typography.Text>
        </Space>
      </Dialog>
    </div>
  )
}

/** M-07 用户与会员：查找（S5b）；分群、自动化运营（S13b，需要 mbr.segment.view）。 */
export function MembersPage() {
  const { can } = useSession()
  return (
    <Card title='用户与会员'>
      <CrumbTabs defaultValue='lookup'>
        <Tabs.TabPanel value='lookup' label='查找'>
          <MemberLookup />
        </Tabs.TabPanel>
        {can('mbr.segment.view') && (
          <Tabs.TabPanel value='segments' label='分群' destroyOnHide>
            <SegmentsPanel />
          </Tabs.TabPanel>
        )}
        {can('mbr.segment.view') && (
          <Tabs.TabPanel value='automation' label='自动化' destroyOnHide>
            <AutomationPanel />
          </Tabs.TabPanel>
        )}
      </CrumbTabs>
    </Card>
  )
}
