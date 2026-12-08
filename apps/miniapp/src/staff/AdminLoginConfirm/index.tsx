import { Button, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav, toast } from '@/adapters'
import Icon from '@/components/Icon'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { call, errorText } from '@/services/api'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

type Status = 'loading' | 'ready' | 'done' | 'error'

/**
 * 后台扫码登录确认（IAM-06）：扫码只打开本页并通知后台"已扫码"，
 * 必须点"确认登录"后台才会登录（硬性规则 7）；点"拒绝"则这个二维码作废。
 */
export default function AdminLoginConfirm() {
  usePageView('AdminLogin')
  const { params } = useRouter()
  const text = params.text ? decodeURIComponent(params.text) : ''
  const { session } = useSession({ staff: true })
  const [status, setStatus] = useState<Status>('loading')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!session) return
    call('/api/v1/iam/admin-login/scan', { method: 'POST', body: { qr_text: text }, idempotent: false })
      .then(() => setStatus('ready'))
      .catch((e) => {
        setStatus('error')
        setMessage(errorText(e))
      })
  }, [session, text])

  const decide = async (ok: boolean) => {
    setBusy(true)
    try {
      await call(`/api/v1/iam/admin-login/${ok ? 'confirm' : 'reject'}`, {
        method: 'POST',
        body: { qr_text: text },
        idempotent: false
      })
      setStatus('done')
      setMessage(ok ? '已确认，后台正在登录' : '已拒绝，这个二维码不能再用')
      toast(ok ? '已确认登录' : '已拒绝')
    } catch (e) {
      setStatus('error')
      setMessage(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <View className='page page--with-bar alc'>
      {/* 定稿「后台登录」：电脑图标 + 大标题 + 以谁的身份登录，下方提醒，按钮在底部 */}
      <View className='al-hero'>
        <View className='al-hero__icon'>
          <Icon name='monitor' size={88} />
        </View>
        {status === 'loading' && <Text className='muted'>正在读取登录请求…</Text>}
        {status === 'ready' && (
          <>
            <Text className='al-hero__title'>在电脑上登录店长后台？</Text>
            <Text className='muted'>
              以 <Text className='al-hero__who'>{session?.staff?.role_name} · {session?.staff?.display_name}</Text> 的身份登录
            </Text>
          </>
        )}
        {(status === 'done' || status === 'error') && <Text className={status === 'error' ? 'error' : ''}>{message}</Text>}
      </View>
      {status === 'ready' && (
        <View className='note note--warn'>扫码只通知后台“已扫码”。必须点“确认登录”后台才会登录；点“拒绝”这个二维码作废。不是你本人在操作请拒绝。</View>
      )}
      <View className='bottom-bar al-bar'>
        {status === 'ready' ? (
          <>
            <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={() => decide(true)}>
              确认登录
            </Button>
            <Button disabled={busy || undefined} onClick={() => decide(false)}>
              拒绝
            </Button>
          </>
        ) : (
          <Button onClick={() => nav.backOr(ROUTES.staff.S09More)}>返回</Button>
        )}
      </View>
    </View>
  )
}
