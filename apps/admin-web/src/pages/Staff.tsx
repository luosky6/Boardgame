import { CrumbTabs } from '../components/CrumbTabs'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import {
  Button,
  Card,
  Checkbox,
  Dialog,
  Input,
  InputNumber,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Typography
} from 'tdesign-react'
import { api, unwrap, type Schemas } from '../api'
import { tt, useT } from '../i18n'
import { usePasswordMinLength } from '../limits'
import { Qr } from '../components/Qr'
import { fmtTime, useWrite } from './common'
import { WorkPanel } from './ops/Work'
import { groupText, labelText, MenusPanel, PermissionsPanel, usePermissions } from './staff/Catalog'

type Staff = Schemas['StaffOut']
type Role = Schemas['RoleOut']
type Invite = Schemas['InviteOut']
const useRoles = () =>
  useQuery({ queryKey: ['roles'], queryFn: () => unwrap(api.GET('/api/v1/iam/roles')) }).data ?? []

/** M-09 员工（IAM-06）：员工列表、按用户编号添加、账号密码账号（S11 §9.4）、邀请码、角色与权限点、工作量；权限点名称和后台菜单（S28b）。 */
export function StaffPage() {
  const { t } = useT()
  return (
    <Card title={t('员工')}>
      <CrumbTabs defaultValue='staff'>
        <Tabs.TabPanel value='staff' label={t('员工')}>
          <StaffList />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='invite' label={t('邀请绑定')}>
          <InvitePanel />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='work' label={t('工作量')}>
          <WorkPanel />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='roles' label={t('角色与权限')}>
          <Roles />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='permissions' label={t('权限点')}>
          <PermissionsPanel />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='menus' label={t('菜单')}>
          <MenusPanel />
        </Tabs.TabPanel>
      </CrumbTabs>
    </Card>
  )
}

// ---------- 员工 ----------

function StaffList() {
  const { t } = useT()
  const minLength = usePasswordMinLength()
  const { data = [] } = useQuery({ queryKey: ['staff'], queryFn: () => unwrap(api.GET('/api/v1/iam/staff')) })
  const roles = useRoles()
  const roleOptions = roles.map((r) => ({ label: tt(r.name), value: r.id }))
  const [edit, setEdit] = useState<Staff>()
  const [add, setAdd] = useState<{ user_code: string; role_id: string; display_name: string }>()
  const [account, setAccount] = useState<{ username: string; display_name: string; role_id: string; password: string }>()
  const [reset, setReset] = useState<{ staff: Staff; password: string }>()

  const save = useWrite(
    (s: Staff) =>
      unwrap(
        api.PUT('/api/v1/iam/staff/{staff_id}', {
          params: { path: { staff_id: s.id } },
          body: { role_id: s.role_id, display_name: s.display_name, status: s.status, version: s.version }
        })
      ),
    [['staff']]
  )
  const create = useWrite(
    (a: NonNullable<typeof add>) =>
      unwrap(
        api.POST('/api/v1/iam/staff', {
          body: { user_code: a.user_code.trim().toUpperCase(), role_id: a.role_id, display_name: a.display_name || null }
        })
      ),
    [['staff']],
    t('已添加')
  )
  const createAccount = useWrite(
    (a: NonNullable<typeof account>) => unwrap(api.POST('/api/v1/iam/staff-accounts', { body: a })),
    [['staff']],
    t('已添加账号，对方首次登录时需要修改密码')
  )
  const resetPassword = useWrite(
    (r: NonNullable<typeof reset>) =>
      unwrap(
        api.POST('/api/v1/iam/staff/{staff_id}/password', {
          params: { path: { staff_id: r.staff.id } },
          body: { password: r.password }
        })
      ),
    [['staff']],
    t('已重置，对方下次登录时需要修改密码')
  )

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space>
        <Button disabled={!roles.length} onClick={() => setAdd({ user_code: '', role_id: roles[0]?.id ?? '', display_name: '' })}>
          {t('按用户编号添加')}
        </Button>
        <Button
          variant='outline'
          disabled={!roles.length}
          onClick={() =>
            setAccount({ username: '', display_name: '', role_id: roles.find((r) => r.code === 'staff')?.id ?? roles[0]?.id ?? '', password: '' })
          }
        >
          {t('添加账号（账号密码登录后台）')}
        </Button>
      </Space>
      <Table
        rowKey='id'
        data={data}
        columns={[
          { colKey: 'display_name', title: t('显示名') },
          { colKey: 'user', title: t('用户编号'), cell: ({ row }: { row: Staff }) => row.user.code },
          { colKey: 'phone', title: t('手机号'), cell: ({ row }: { row: Staff }) => row.user.phone_masked ?? '—' },
          { colKey: 'role_name', title: t('角色'), cell: ({ row }: { row: Staff }) => tt(row.role_name) },
          {
            colKey: 'username',
            title: t('登录账号'),
            cell: ({ row }: { row: Staff }) => row.username ?? t('微信扫码')
          },
          {
            colKey: 'status',
            title: t('状态'),
            cell: ({ row }: { row: Staff }) =>
              row.status === 'ACTIVE' ? <Tag theme='success'>{t('在职')}</Tag> : <Tag>{t('已停用')}</Tag>
          },
          {
            colKey: 'op',
            title: t('操作'),
            width: 180,
            cell: ({ row }: { row: Staff }) => (
              <Space size={4}>
                <Button variant='text' onClick={() => setEdit(row)}>
                  {t('编辑')}
                </Button>
                {row.username && (
                  <Button variant='text' onClick={() => setReset({ staff: row, password: '' })}>
                    {t('重置密码')}
                  </Button>
                )}
              </Space>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>{t('停用员工后，后台登录立即失效，小程序里的员工功能立即不可用；顾客功能照常。')}</Typography.Text>

      <Dialog
        visible={!!edit}
        header={t('编辑员工')}
        onClose={() => setEdit(undefined)}
        confirmLoading={save.isPending}
        onConfirm={() => edit && save.mutate(edit, { onSuccess: () => setEdit(undefined) })}
      >
        {edit && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input label={t('显示名：')} value={edit.display_name} onChange={(v) => setEdit({ ...edit, display_name: String(v) })} />
            <Select label={t('角色：')} value={edit.role_id} options={roleOptions} onChange={(v) => setEdit({ ...edit, role_id: String(v) })} />
            <Select
              label={t('状态：')}
              value={edit.status}
              options={[
                { label: t('在职'), value: 'ACTIVE' },
                { label: t('停用'), value: 'DISABLED' }
              ]}
              onChange={(v) => setEdit({ ...edit, status: v as Staff['status'] })}
            />
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!account}
        header={t('添加账号')}
        onClose={() => setAccount(undefined)}
        confirmLoading={createAccount.isPending}
        onConfirm={() => account && createAccount.mutate(account, { onSuccess: () => setAccount(undefined) })}
      >
        {account && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Typography.Text theme='secondary'>
              {t('账号密码只用于登录后台。对方首次登录必须修改初始密码；也可以之后再绑定微信（邀请码）使用小程序。')}
            </Typography.Text>
            <Input
              label={t('账号名：')}
              placeholder={t('小写字母开头，3~32 位，如 wang.li')}
              value={account.username}
              onChange={(v) => setAccount({ ...account, username: String(v) })}
            />
            <Input label={t('显示名：')} value={account.display_name} onChange={(v) => setAccount({ ...account, display_name: String(v) })} />
            <Select label={t('角色：')} value={account.role_id} options={roleOptions} onChange={(v) => setAccount({ ...account, role_id: String(v) })} />
            <Input
              label={t('初始密码：')}
              type='password'
              placeholder={minLength ? t('至少 {{count}} 个字符', { count: minLength }) : undefined}
              autocomplete='new-password'
              value={account.password}
              onChange={(v) => setAccount({ ...account, password: String(v) })}
            />
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!reset}
        header={reset ? t('重置密码：{{name}}（{{username}}）', { name: reset.staff.display_name, username: reset.staff.username }) : ''}
        onClose={() => setReset(undefined)}
        confirmLoading={resetPassword.isPending}
        onConfirm={() => reset && resetPassword.mutate(reset, { onSuccess: () => setReset(undefined) })}
      >
        {reset && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Typography.Text theme='secondary'>{t('设一个临时密码告诉对方；对方下次登录必须修改。重置会同时解除"输错次数过多"的锁定。')}</Typography.Text>
            <Input
              label={t('临时密码：')}
              type='password'
              placeholder={minLength ? t('至少 {{count}} 个字符', { count: minLength }) : undefined}
              autocomplete='new-password'
              value={reset.password}
              onChange={(v) => setReset({ ...reset, password: String(v) })}
            />
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!add}
        header={t('按用户编号添加员工')}
        onClose={() => setAdd(undefined)}
        confirmLoading={create.isPending}
        onConfirm={() => add && create.mutate(add, { onSuccess: () => setAdd(undefined) })}
      >
        {add && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Typography.Text theme='secondary'>{t('请对方先登录小程序，在"我的"页面查看用户编号（如 U000123）。')}</Typography.Text>
            <Input label={t('用户编号：')} value={add.user_code} onChange={(v) => setAdd({ ...add, user_code: String(v) })} />
            <Select label={t('角色：')} value={add.role_id} options={roleOptions} onChange={(v) => setAdd({ ...add, role_id: String(v) })} />
            <Input
              label={t('显示名：')}
              placeholder={t('可不填，默认用昵称')}
              value={add.display_name}
              onChange={(v) => setAdd({ ...add, display_name: String(v) })}
            />
          </Space>
        )}
      </Dialog>
    </Space>
  )
}

// ---------- 邀请码 ----------

function InvitePanel() {
  const { t } = useT()
  const roles = useRoles()
  const [roleId, setRoleId] = useState<string>()
  const [hours, setHours] = useState(24)
  const [invite, setInvite] = useState<Invite>()
  const create = useWrite(
    () =>
      unwrap(api.POST('/api/v1/iam/staff-invites', { body: { role_id: roleId ?? roles[0]?.id ?? '', valid_hours: hours } })).then(
        setInvite
      ),
    [],
    t('已生成邀请码')
  )
  return (
    <Space direction='vertical' style={{ paddingTop: 16 }}>
      <Space align='center'>
        <Select
          label={t('角色：')}
          style={{ width: 220 }}
          value={roleId ?? roles[0]?.id}
          options={roles.map((r) => ({ label: tt(r.name), value: r.id }))}
          onChange={(v) => setRoleId(String(v))}
        />
        <InputNumber label={t('有效小时：')} min={1} max={168} value={hours} onChange={(v) => setHours(Number(v))} />
        <Button loading={create.isPending} disabled={!roles.length} onClick={() => create.mutate(undefined)}>
          {t('生成一次性邀请码')}
        </Button>
      </Space>
      {invite && (
        <Card bordered>
          <Space direction='vertical' align='center'>
            <Qr text={invite.text} />
            <Typography.Text>
              {t('角色：{{role}} · 有效期至 {{time}}', { role: invite.role_name, time: fmtTime(invite.expires_at) })}
            </Typography.Text>
            <Typography.Text copyable theme='secondary'>
              {invite.text}
            </Typography.Text>
            <Typography.Text theme='secondary'>{t('让店员用小程序"扫一扫"扫描并确认绑定。用过一次即失效。')}</Typography.Text>
          </Space>
        </Card>
      )}
    </Space>
  )
}

// ---------- 角色与权限 ----------

function Roles() {
  const { t } = useT()
  const roles = useRoles()
  // 停用的、当前版本不认识的权限点不能分配
  const perms = usePermissions().filter((p) => p.assignable)
  const groups = [...new Set(perms.map((p) => p.group_name))]
  const [edit, setEdit] = useState<{ id?: string; code: string; name: string; permissions: string[]; version?: number; locked?: boolean }>()
  const save = useWrite(
    (r: NonNullable<typeof edit>) =>
      unwrap(
        r.id
          ? api.PUT('/api/v1/iam/roles/{role_id}', {
              params: { path: { role_id: r.id } },
              body: { name: r.name, permissions: r.permissions, version: r.version ?? 0 }
            })
          : api.POST('/api/v1/iam/roles', { body: { code: r.code, name: r.name, permissions: r.permissions } })
      ),
    [['roles']]
  )
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Button onClick={() => setEdit({ code: '', name: '', permissions: perms.filter((p) => p.staff_default).map((p) => p.code) })}>
        {t('新建角色')}
      </Button>
      <Table
        rowKey='id'
        data={roles}
        columns={[
          { colKey: 'name', title: t('名称'), cell: ({ row }: { row: Role }) => tt(row.name) },
          { colKey: 'code', title: t('编号') },
          { colKey: 'is_preset', title: t('预设'), cell: ({ row }: { row: Role }) => (row.is_preset ? t('是') : t('否')) },
          {
            colKey: 'permissions',
            title: t('权限点'),
            cell: ({ row }: { row: Role }) => (row.code === 'manager' ? t('全部') : t('{{n}} 项', { n: row.permissions.length }))
          },
          {
            colKey: 'op',
            title: t('操作'),
            cell: ({ row }: { row: Role }) => (
              <Button
                variant='text'
                onClick={() =>
                  setEdit({
                    id: row.id,
                    code: row.code,
                    name: row.name,
                    permissions: row.permissions,
                    version: row.version,
                    locked: row.code === 'manager'
                  })
                }
              >
                {row.code === 'manager' ? t('查看') : t('编辑')}
              </Button>
            )
          }
        ]}
      />
      <Dialog
        width={720}
        visible={!!edit}
        header={edit?.id ? t('角色：{{name}}', { name: tt(edit.name) }) : t('新建角色')}
        onClose={() => setEdit(undefined)}
        confirmBtn={edit?.locked ? null : t('保存')}
        confirmLoading={save.isPending}
        onConfirm={() => edit && save.mutate(edit, { onSuccess: () => setEdit(undefined) })}
      >
        {edit && (
          <Space direction='vertical' style={{ width: '100%' }}>
            {!edit.id && (
              <Input label={t('编号：')} placeholder={t('小写字母开头，如 senior_staff')} value={edit.code} onChange={(v) => setEdit({ ...edit, code: String(v) })} />
            )}
            <Input label={t('名称：')} disabled={edit.locked} value={edit.name} onChange={(v) => setEdit({ ...edit, name: String(v) })} />
            {edit.locked && <Typography.Text theme='secondary'>{t('店长拥有全部权限点，不能修改。')}</Typography.Text>}
            {groups.map((g) => (
              <div key={g}>
                <Typography.Text strong>{groupText(perms.find((p) => p.group_name === g)!)}</Typography.Text>
                <Checkbox.Group
                  disabled={edit.locked}
                  value={edit.locked ? perms.map((p) => p.code) : edit.permissions}
                  options={perms
                    .filter((p) => p.group_name === g)
                    .map((p) => ({ label: p.requires_reason ? t('{{label}}（需原因）', { label: labelText(p) }) : labelText(p), value: p.code }))}
                  onChange={(v) => {
                    const others = edit.permissions.filter((c) => perms.find((p) => p.code === c)?.group_name !== g)
                    setEdit({ ...edit, permissions: [...others, ...(v as string[])] })
                  }}
                />
              </div>
            ))}
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
