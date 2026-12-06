import { Button, Input, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav, toast } from '@/adapters'
import { ROUTES } from '@/routes'
import { call, errorText } from '@/services/api'
import { setMode } from '@/services/mode'
import { clearSessionCache, displayName, hasToken, loadSession, type SessionInfo } from '@/services/session'
import { usePageView } from '@/hooks/usePageView'

/**
 * 员工邀请确认（IAM-06）：扫店长生成的邀请码后打开，用户点"确认绑定"才绑定（硬性规则 7）。
 * 邀请码一次性、限时有效。
 */
export default function InviteConfirm() {
  usePageView('Invite')
  const { params } = useRouter()
  const text = params.text ? decodeURIComponent(params.text) : ''
  const [session, setSession] = useState<SessionInfo | null>()
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!hasToken()) {
      const self = `${ROUTES.customer.InviteConfirm}?text=${encodeURIComponent(text)}`
      nav.reLaunch(`${ROUTES.customer.C15Login}?next=${encodeURIComponent(self)}`)
      return
    }
    loadSession(true).then(setSession).catch(() => setSession(null))
  }, [text])

  const accept = async () => {
    setBusy(true)
    try {
      await call('/api/v1/iam/staff-invites/accept', {
        method: 'POST',
        body: { text, display_name: name.trim() || null }
      })
      clearSessionCache()
      setMode('staff')
      toast('绑定成功')
      nav.reLaunch(ROUTES.staff.S01Tables)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  if (!session) return <View className='page' />
  if (session.staff) {
    return (
      <View className='page'>
        <View className='card'>
          <Text>你已经是本店员工（{session.staff.role_name}），不需要再绑定。</Text>
        </View>
        <Button onClick={() => nav.reLaunch(ROUTES.entry)}>返回</Button>
      </View>
    )
  }
  return (
    <View className='page'>
      <View className='card'>
        <View className='card__title'>
          <Text>绑定为本店员工</Text>
        </View>
        <View className='muted'>
          <Text>
            当前账号：{displayName(session.user)}（{session.user.code}）。绑定后可以使用店员工作台，角色由店长在邀请时指定。
          </Text>
        </View>
        <Input
          className='field'
          placeholder='员工显示名（可不填，默认用昵称）'
          maxlength={20}
          value={name}
          onInput={(e) => setName(e.detail.value)}
        />
      </View>
      <View className='actions'>
        <Button type='primary' loading={busy || undefined} disabled={(busy || !text) || undefined} onClick={accept}>
          确认绑定
        </Button>
        <Button onClick={() => nav.reLaunch(ROUTES.entry)}>取消</Button>
      </View>
    </View>
  )
}
