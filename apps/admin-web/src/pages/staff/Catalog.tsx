import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Dialog, Input, InputNumber, Select, Space, Switch, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { pickText, useT } from '../../i18n'
import { ICON_NAMES, NavIcon } from '../../NavIcon'
import { menuTitle, useSession } from '../../session'
import { useWrite } from '../common'

type Permission = Schemas['PermissionOut']
type Menu = Schemas['MenuOut']

export const labelText = (p: Permission) => pickText({ zh: p.label, en: p.label_en, ja: p.label_ja })
export const groupText = (p: Permission) => pickText({ zh: p.group_name, en: p.group_en, ja: p.group_ja })

export const usePermissions = () =>
  useQuery({ queryKey: ['permissions'], queryFn: () => unwrap(api.GET('/api/v1/iam/permissions')) }).data ?? []

/** 只有店长能改（后端同样校验），其他有员工管理权的人只能看 */
const useIsManager = () => useSession().session?.staff?.role_code === 'manager'

const full = { width: '100%' } as const

/** M-09「权限点」（S28b）：改名称、分组、排序；编码和需不需要原因随版本走，只读 */
export function PermissionsPanel() {
  const { t } = useT()
  const perms = usePermissions()
  const canEdit = useIsManager()
  const [edit, setEdit] = useState<Permission>()
  const save = useWrite(
    (p: Permission) =>
      unwrap(
        api.PUT('/api/v1/iam/permissions/{code}', {
          params: { path: { code: p.code } },
          body: {
            label: p.label,
            label_en: p.label_en,
            label_ja: p.label_ja,
            group_name: p.group_name,
            group_en: p.group_en,
            group_ja: p.group_ja,
            sort: p.sort,
            version: p.version
          }
        })
      ),
    [['permissions']]
  )
  const field = (key: 'label' | 'label_en' | 'label_ja' | 'group_name' | 'group_en' | 'group_ja', label: string, max: number) =>
    edit && <Input label={label} maxlength={max} value={edit[key] ?? ''} onChange={(v) => setEdit({ ...edit, [key]: String(v) })} />
  return (
    <Space direction='vertical' style={{ ...full, paddingTop: 16 }}>
      <Typography.Text theme='secondary'>
        {t('这里只改名称和分组的显示。哪个操作需要哪个权限点由程序固定；给谁什么权限在"角色与权限"里改。')}
      </Typography.Text>
      <Table
        rowKey='code'
        data={perms}
        columns={[
          { colKey: 'group_name', title: t('分组'), width: 130, cell: ({ row }: { row: Permission }) => groupText(row) },
          { colKey: 'label', title: t('名称'), width: 240, cell: ({ row }: { row: Permission }) => labelText(row) },
          { colKey: 'code', title: t('编码'), width: 210 },
          { colKey: 'sort', title: t('排序'), width: 80 },
          { colKey: 'staff_default', title: t('店员默认'), width: 100, cell: ({ row }: { row: Permission }) => (row.staff_default ? t('是') : t('否')) },
          { colKey: 'requires_reason', title: t('需填原因'), width: 100, cell: ({ row }: { row: Permission }) => (row.requires_reason ? t('是') : t('否')) },
          {
            colKey: 'assignable',
            title: t('状态'),
            width: 100,
            cell: ({ row }: { row: Permission }) => (row.assignable ? <Tag theme='success'>{t('使用中')}</Tag> : <Tag>{t('已停用')}</Tag>)
          },
          ...(canEdit
            ? [
                {
                  colKey: 'op',
                  fixed: 'right' as const,
                  title: t('操作'),
                  width: 80,
                  cell: ({ row }: { row: Permission }) => (
                    <Button variant='text' onClick={() => setEdit(row)}>
                      {t('编辑')}
                    </Button>
                  )
                }
              ]
            : [])
        ]}
      />
      <Dialog
        visible={!!edit}
        header={t('编辑权限点：{{code}}', { code: edit?.code ?? '' })}
        onClose={() => setEdit(undefined)}
        confirmLoading={save.isPending}
        confirmBtn={{ content: t('保存'), disabled: !edit?.label.trim() || !edit.group_name.trim() }}
        onConfirm={() => edit && save.mutate(edit, { onSuccess: () => setEdit(undefined) })}
      >
        {edit && (
          <Space direction='vertical' style={full}>
            <Typography.Text theme='secondary'>{t('改了中文后，请同时检查英文和日文；不填就显示中文。')}</Typography.Text>
            {field('label', t('名称（中文）：'), 64)}
            {field('label_en', t('名称（英文）：'), 128)}
            {field('label_ja', t('名称（日文）：'), 128)}
            {field('group_name', t('分组（中文）：'), 32)}
            {field('group_en', t('分组（英文）：'), 64)}
            {field('group_ja', t('分组（日文）：'), 64)}
            <InputNumber label={t('排序：')} min={0} max={99999} value={edit.sort} onChange={(v) => setEdit({ ...edit, sort: Number(v) || 0 })} />
          </Space>
        )}
      </Dialog>
    </Space>
  )
}

/** M-09「菜单」（S28b）：改名称、图标、顺序、是否显示、所需权限点；路径和打开方式固定 */
export function MenusPanel() {
  const { t } = useT()
  const perms = usePermissions()
  const canEdit = useIsManager()
  const { data: menus = [] } = useQuery({ queryKey: ['menus-admin'], queryFn: () => unwrap(api.GET('/api/v1/iam/menus')) })
  const [edit, setEdit] = useState<Menu>()
  const save = useWrite(
    (m: Menu) =>
      unwrap(
        api.PUT('/api/v1/iam/menus/{code}', {
          params: { path: { code: m.code } },
          body: {
            title: m.title,
            title_en: m.title_en,
            title_ja: m.title_ja,
            summary: m.summary,
            summary_en: m.summary_en,
            summary_ja: m.summary_ja,
            icon: m.icon,
            sort: m.sort,
            visible: m.visible,
            permissions: m.permissions,
            version: m.version
          }
        })
      ),
    [['menus-admin'], ['menus']]
  )
  const permText = (code: string) => {
    const p = perms.find((x) => x.code === code)
    return p ? labelText(p) : code
  }
  const field = (key: 'title' | 'title_en' | 'title_ja' | 'summary' | 'summary_en' | 'summary_ja', label: string, max: number) =>
    edit && <Input label={label} maxlength={max} value={edit[key] ?? ''} onChange={(v) => setEdit({ ...edit, [key]: String(v) })} />
  return (
    <Space direction='vertical' style={{ ...full, paddingTop: 16 }}>
      <Typography.Text theme='secondary'>
        {t('隐藏只是不在导航里显示：知道网址的人仍能打开页面，能看到和操作什么始终由权限决定。')}
      </Typography.Text>
      <Table
        rowKey='code'
        data={menus}
        columns={[
          { colKey: 'code', title: t('编号'), width: 130 },
          {
            colKey: 'title',
            title: t('名称'),
            width: 160,
            cell: ({ row }: { row: Menu }) => (
              <Space size={8} align='center'>
                <NavIcon name={row.icon} />
                {menuTitle(row)}
              </Space>
            )
          },
          { colKey: 'placement', title: t('位置'), width: 80, cell: ({ row }: { row: Menu }) => (row.placement === 'SIDEBAR' ? t('侧栏') : t('顶栏')) },
          { colKey: 'sort', title: t('排序'), width: 80 },
          {
            colKey: 'permissions',
            title: t('所需权限点（有其一即可）'),
            width: 260,
            cell: ({ row }: { row: Menu }) => (row.permissions.length ? row.permissions.map(permText).join(' / ') : t('所有员工可见'))
          },
          {
            colKey: 'visible',
            title: t('状态'),
            width: 100,
            cell: ({ row }: { row: Menu }) => (row.visible ? <Tag theme='success'>{t('显示')}</Tag> : <Tag>{t('已隐藏')}</Tag>)
          },
          ...(canEdit
            ? [
                {
                  colKey: 'op',
                  fixed: 'right' as const,
                  title: t('操作'),
                  width: 80,
                  cell: ({ row }: { row: Menu }) => (
                    <Button variant='text' onClick={() => setEdit(row)}>
                      {t('编辑')}
                    </Button>
                  )
                }
              ]
            : [])
        ]}
      />
      <Dialog
        width={560}
        visible={!!edit}
        header={t('编辑菜单：{{code}}', { code: edit?.code ?? '' })}
        onClose={() => setEdit(undefined)}
        confirmLoading={save.isPending}
        confirmBtn={{ content: t('保存'), disabled: !edit?.title.trim() || !edit.summary.trim() }}
        onConfirm={() => edit && save.mutate(edit, { onSuccess: () => setEdit(undefined) })}
      >
        {edit && (
          <Space direction='vertical' style={full}>
            <Typography.Text theme='secondary'>{t('改了中文后，请同时检查英文和日文；不填就显示中文。')}</Typography.Text>
            {field('title', t('名称（中文）：'), 32)}
            {field('title_en', t('名称（英文）：'), 64)}
            {field('title_ja', t('名称（日文）：'), 64)}
            {field('summary', t('说明（中文）：'), 200)}
            {field('summary_en', t('说明（英文）：'), 300)}
            {field('summary_ja', t('说明（日文）：'), 300)}
            <Select
              label={t('图标：')}
              value={edit.icon}
              valueDisplay={<NavIcon name={edit.icon} />}
              onChange={(v) => setEdit({ ...edit, icon: String(v) })}
            >
              {ICON_NAMES.map((name) => (
                <Select.Option key={name} value={name} label={name}>
                  <Space size={8} align='center'>
                    <NavIcon name={name} />
                    {name}
                  </Space>
                </Select.Option>
              ))}
            </Select>
            <InputNumber label={t('排序：')} min={0} max={99999} value={edit.sort} onChange={(v) => setEdit({ ...edit, sort: Number(v) || 0 })} />
            {edit.locked && <Typography.Text theme='warning'>{t('这个菜单受保护，不能隐藏，也不能改所需权限点；否则没有入口改回来。')}</Typography.Text>}
            <Space align='center'>
              <Typography.Text>{t('在导航里显示')}</Typography.Text>
              <Switch value={edit.visible} disabled={edit.locked} onChange={(v) => setEdit({ ...edit, visible: Boolean(v) })} />
            </Space>
            <Select
              label={t('所需权限点：')}
              multiple
              filterable
              disabled={edit.locked}
              placeholder={t('不选表示所有员工可见')}
              value={edit.permissions}
              options={perms
                .filter((p) => p.assignable || edit.permissions.includes(p.code))
                .map((p) => ({ label: labelText(p), value: p.code }))}
              onChange={(v) => setEdit({ ...edit, permissions: v as string[] })}
            />
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
