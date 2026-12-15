import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, InputNumber, Space, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useWrite } from '../common'
import { useT } from '../../i18n'

const LABEL = { display: 'inline-block', width: 260, textAlign: 'right' } as const

/** 员工密码最少字符数（S23，iam.settings）：只影响之后设置 / 修改的密码，已设的密码不要求重设。 */
function PasswordRule() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['iam-settings'], queryFn: () => unwrap(api.GET('/api/v1/iam/settings')) })
  const [form, setForm] = useState<Schemas['IamSettings']>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/iam/settings', { body: form! })), [['iam-settings'], ['iam-password-policy']], t('已保存'))
  if (!form) return null
  return (
    <Space direction='vertical'>
      <Space align='center'>
        <span style={LABEL}>{t('员工密码最少字符数')}：</span>
        <InputNumber
          style={{ width: 180 }}
          min={8}
          max={32}
          suffix={t('字符')}
          value={form.password_min_length}
          onChange={(v) => setForm({ ...form, password_min_length: Number(v) })}
        />
        <Typography.Text theme='secondary'>{t('允许 8~32 个字符；已设的密码不要求重设，下次设置或修改密码时按新长度校验')}</Typography.Text>
      </Space>
      <div>
        <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
          {t('保存密码规则')}
        </Button>
      </div>
    </Space>
  )
}

/** 点单数量上限、营业报表最长日期范围（S23，txn.settings）：只影响之后的操作。 */
function TxnRule() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['txn-settings'], queryFn: () => unwrap(api.GET('/api/v1/txn/settings')) })
  const [form, setForm] = useState<Schemas['TxnSettings']>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/txn/settings', { body: form! })), [['txn-settings']], t('已保存'))
  if (!form) return null
  return (
    <Space direction='vertical'>
      <Space align='center'>
        <span style={LABEL}>{t('点单单项数量上限')}：</span>
        <InputNumber style={{ width: 180 }} min={1} max={999} suffix={t('件')} value={form.cart_qty_max} onChange={(v) => setForm({ ...form, cart_qty_max: Number(v) })} />
        <Typography.Text theme='secondary'>{t('允许 1~999 件；已有的订单不追溯')}</Typography.Text>
      </Space>
      <Space align='center'>
        <span style={LABEL}>{t('营业报表、总览最长日期范围')}：</span>
        <InputNumber style={{ width: 180 }} min={1} max={366} suffix={t('天')} value={form.report_max_days} onChange={(v) => setForm({ ...form, report_max_days: Number(v) })} />
        <Typography.Text theme='secondary'>{t('允许 1~366 天')}</Typography.Text>
      </Space>
      <div>
        <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
          {t('保存点单与报表设置')}
        </Button>
      </div>
    </Space>
  )
}

/** 其他规则上限（S23）：密码长度归 iam，点单数量、报表范围归 txn，各自保存。 */
export function LimitRules() {
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }} size={24}>
      <PasswordRule />
      <TxnRule />
    </Space>
  )
}
