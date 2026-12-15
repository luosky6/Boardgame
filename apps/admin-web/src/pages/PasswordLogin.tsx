import { useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { Alert, Button, Input, Space, Typography } from 'tdesign-react'
import { api, errorText, setToken, unwrap, type Schemas } from '../api'
import { useT } from '../i18n'
import { usePasswordMinLength } from '../limits'

type LoginOut = Schemas['LoginOut']

/**
 * 账号密码登录（内置管理员 admin，S11 spec §9.1）。
 * 用初始密码登录时后端不发令牌，本页切换到"修改密码"，改完直接进入后台。
 */
export function PasswordLogin() {
  const { t } = useT()
  const minLength = usePasswordMinLength()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [username, setUsername] = useState('admin')
  const [password, setPassword] = useState('')
  const [mustChange, setMustChange] = useState(false)
  const [newPassword, setNewPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const enter = (login: LoginOut) => {
    setToken(login.token)
    qc.clear()
    navigate('/', { replace: true })
  }

  const submit = async () => {
    setError('')
    if (mustChange && newPassword !== confirm) {
      setError(t('两次输入的新密码不一致'))
      return
    }
    setBusy(true)
    try {
      const r = mustChange
        ? await unwrap(
            api.POST('/api/v1/iam/admin-login/password/change', {
              body: { username, password, new_password: newPassword }
            })
          )
        : await unwrap(api.POST('/api/v1/iam/admin-login/password', { body: { username, password } }))
      if (r.login) enter(r.login)
      else if (r.must_change) setMustChange(true)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const field = (label: string, input: ReactNode) => (
    <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
      <Typography.Text style={{ width: 80, flexShrink: 0, textAlign: 'right' }}>{label}</Typography.Text>
      <div style={{ flex: 1 }}>{input}</div>
    </div>
  )

  return (
    <Space direction='vertical' size={16} style={{ width: '100%' }}>
      {field(
        t('账号'),
        <Input value={username} onChange={(v) => setUsername(String(v))} disabled={mustChange} autocomplete='username' />
      )}
      {field(
        mustChange ? t('原密码') : t('密码'),
        <Input
          type='password'
          value={password}
          onChange={(v) => setPassword(String(v))}
          onEnter={submit}
          disabled={mustChange}
          autocomplete='current-password'
        />
      )}
      {mustChange && (
        <>
          <Alert theme='warning' message={minLength ? t('首次登录（或密码已被重置）必须修改密码：至少 {{count}} 个字符，不能是账号名或初始密码。', { count: minLength }) : t('首次登录（或密码已被重置）必须修改密码，不能是账号名或初始密码。')} />
          {field(
            t('新密码'),
            <Input type='password' value={newPassword} onChange={(v) => setNewPassword(String(v))} autocomplete='new-password' />
          )}
          {field(
            t('确认新密码'),
            <Input
              type='password'
              value={confirm}
              onChange={(v) => setConfirm(String(v))}
              onEnter={submit}
              autocomplete='new-password'
            />
          )}
        </>
      )}
      {error && <Alert theme='error' message={error} />}
      <Button theme='primary' block loading={busy} onClick={submit}>
        {mustChange ? t('修改密码并登录') : t('登录')}
      </Button>
    </Space>
  )
}
