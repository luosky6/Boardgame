import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { Alert, Button, Card, Select, Space, Tabs, Typography } from 'tdesign-react'
import { api, errorText, setToken, unwrap, type Schemas } from '../api'
import { Qr } from '../components/Qr'
import { PasswordLogin } from './PasswordLogin'

type Ticket = Schemas['TicketOut']

const STATUS_TEXT: Record<string, string> = {
  PENDING: '请用小程序（店员模式 → 更多 → 扫一扫）扫描二维码',
  SCANNED: '已扫码，请在小程序里点"确认登录"',
  REJECTED: '已在小程序里拒绝登录',
  EXPIRED: '二维码已过期'
}

/** 演示身份（与后端种子数据一致）。模拟扫码只在后端允许模拟登录时可用，生产环境后端会拒绝。 */
const DEMO = [
  { label: '演示店长（demo-manager）', value: 'demo-manager' },
  { label: '演示店员（demo-staff）', value: 'demo-staff' }
]
const MOCK_ENABLED = import.meta.env.VITE_MOCK_LOGIN !== 'false'

/**
 * 后台登录页：扫码登录（员工），或账号密码登录（内置管理员，S11 spec §9.1）。
 */
export function Login() {
  return (
    <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <Card title='桌游店后台' style={{ width: 440 }}>
        <Tabs defaultValue='qr'>
          <Tabs.TabPanel value='qr' label='扫码登录' destroyOnHide>
            <div style={{ paddingTop: 16 }}>
              <QrLogin />
            </div>
          </Tabs.TabPanel>
          <Tabs.TabPanel value='password' label='账号密码' destroyOnHide>
            <div style={{ paddingTop: 16 }}>
              <PasswordLogin />
            </div>
          </Tabs.TabPanel>
        </Tabs>
      </Card>
    </div>
  )
}

/**
 * 后台扫码登录（IAM-06，permissions.md §5）：显示限时二维码 → 员工在小程序扫码并手动确认 → 本页轮询领取令牌。
 */
function QrLogin() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [ticket, setTicket] = useState<Ticket>()
  const [status, setStatus] = useState('PENDING')
  const [error, setError] = useState('')
  const [demo, setDemo] = useState('demo-manager')
  const [simulating, setSimulating] = useState(false)
  const done = useRef(false)

  const newTicket = useCallback(async () => {
    setError('')
    setStatus('PENDING')
    try {
      setTicket(await unwrap(api.POST('/api/v1/iam/admin-login/tickets')))
    } catch (e) {
      setError(errorText(e))
    }
  }, [])

  useEffect(() => {
    newTicket()
  }, [newTicket])

  // 每 2 秒轮询；确认后一次性领取后台令牌
  useEffect(() => {
    if (!ticket || ['REJECTED', 'EXPIRED'].includes(status)) return
    const timer = setInterval(async () => {
      try {
        const r = await unwrap(
          api.POST('/api/v1/iam/admin-login/tickets/{ticket_id}/poll', {
            params: { path: { ticket_id: ticket.ticket_id } },
            body: { poll_secret: ticket.poll_secret }
          })
        )
        setStatus(r.status)
        if (r.login && !done.current) {
          done.current = true
          setToken(r.login.token)
          qc.clear()
          navigate('/', { replace: true })
        }
      } catch (e) {
        setError(errorText(e))
      }
    }, 2000)
    return () => clearInterval(timer)
  }, [ticket, status, navigate, qc])

  // 开发用：以演示身份登录小程序，再替它扫码并确认（走和真机完全相同的接口）
  const simulate = async () => {
    if (!ticket) return
    setSimulating(true)
    try {
      const app = await unwrap(api.POST('/api/v1/iam/auth/wechat-login', { body: { code: `mock:${demo}` } }))
      const headers = { Authorization: `Bearer ${app.token}` }
      const body = { qr_text: ticket.qr_text }
      await unwrap(api.POST('/api/v1/iam/admin-login/scan', { body, headers }))
      await unwrap(api.POST('/api/v1/iam/admin-login/confirm', { body, headers }))
      await api.POST('/api/v1/iam/auth/logout', { headers })
    } catch (e) {
      setError(errorText(e))
    } finally {
      setSimulating(false)
    }
  }

  return (
        <Space direction='vertical' align='center' style={{ width: '100%' }}>
          {ticket && !['REJECTED', 'EXPIRED'].includes(status) && <Qr text={ticket.qr_text} />}
          <Typography.Text>{STATUS_TEXT[status] ?? status}</Typography.Text>
          {['REJECTED', 'EXPIRED'].includes(status) && (
            <Button onClick={newTicket}>刷新二维码</Button>
          )}
          {error && <Alert theme='error' message={error} />}
          {MOCK_ENABLED && ticket && status !== 'REJECTED' && status !== 'EXPIRED' && (
            <Card bordered style={{ width: '100%' }} title='开发环境：模拟扫码'>
              <Space>
                <Select value={demo} options={DEMO} onChange={(v) => setDemo(String(v))} style={{ width: 220 }} />
                <Button loading={simulating} onClick={simulate}>
                  模拟扫码并确认
                </Button>
              </Space>
            </Card>
          )}
        </Space>
  )
}
