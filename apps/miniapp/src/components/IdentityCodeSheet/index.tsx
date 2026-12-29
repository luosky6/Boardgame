import type { components } from '@boardgame/api-client'
import { Image, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { adapterMode, clipboard, toast } from '@/adapters'
import Icon from '@/components/Icon'
import QrCode from '@/components/QrCode'
import { useT } from '@/i18n'
import { call, errorText } from '@/services/api'
import { secondsLeft, startCodeRefresh } from '@/services/identityCode'
import { mbr, type MemberPanel } from '@/services/mbr'
import { membershipStateText } from '@/services/memberText'
import { yuan } from '@/services/money'
import { displayName, loadSession, type MeOut } from '@/services/session'
import './index.scss'

type IdentityCode = components['schemas']['IdentityCodeOut']

interface Props {
  open: boolean
  onClose: () => void
}

/**
 * 会员码弹层（S14a，IAM-05）：底部导航中间按钮和 C-11"出示会员码"共用。
 * 打开期间每 50 秒换码，关闭即停止。码只识别身份，扣款、入桌都要店员确认。
 */
export default function IdentityCodeSheet({ open, onClose }: Props) {
  const { t } = useT()
  const [code, setCode] = useState<IdentityCode | null>(null)
  const [user, setUser] = useState<MeOut | null>(null)
  const [member, setMember] = useState<MemberPanel>()
  const [now, setNow] = useState(Date.now())
  const [failed, setFailed] = useState(false)
  const [round, setRound] = useState(0) // 点一下换新码（用过的码要换）

  useEffect(() => {
    if (!open) return
    let alive = true
    loadSession()
      .then((s) => alive && setUser(s?.user ?? null))
      .catch(() => undefined)
    mbr
      .me()
      .then((m) => alive && setMember(m))
      .catch(() => undefined)
    return () => {
      alive = false
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    let alive = true
    const stop = startCodeRefresh(() => {
      call<IdentityCode>('/api/v1/iam/me/identity-code', { method: 'POST', idempotent: false })
        .then((c) => {
          if (!alive) return
          setFailed(false)
          setCode(c)
        })
        .catch((e) => {
          if (!alive) return
          setFailed(true)
          toast(errorText(e))
        })
    })
    const tick = setInterval(() => setNow(Date.now()), 1000)
    return () => {
      alive = false
      stop()
      clearInterval(tick)
      setCode(null)
      setFailed(false)
    }
  }, [open, round])

  if (!open) return null
  const card = member?.memberships.find((m) => m.state === 'VALID') ?? member?.memberships[0]

  return (
    <View className='code-sheet'>
      <View className='code-sheet__mask' onClick={onClose} />
      <View className='code-sheet__panel'>
        {/* 定稿：顶部拖动条，点遮罩关闭 */}
        <View className='code-sheet__handle' onClick={onClose} />
        <View className='code-sheet__head'>
          <View className='code-sheet__me'>
            {user?.avatar_url ? (
              <Image className='code-sheet__avatar' src={user.avatar_url} mode='aspectFill' />
            ) : (
              <Text className='code-sheet__avatar code-sheet__avatar--empty'>{user ? displayName(user).slice(0, 1) : ''}</Text>
            )}
            <View className='code-sheet__who'>
              <Text className='code-sheet__name'>{user ? displayName(user) : ' '}</Text>
              <Text className='muted'>
                {card ? `${card.product_name} · ${membershipStateText(card.state)}` : t('普通用户')}
                {member?.wallet.total_fen ? ` · ${t('储值')} ${yuan(member.wallet.total_fen)}` : ''}
              </Text>
            </View>
          </View>
          <Text className='code-sheet__close' onClick={onClose}>
            ×
          </Text>
        </View>
        <View className='code-sheet__qr' onClick={() => setRound((n) => n + 1)}>
          {code ? <QrCode text={code.text} size={220} /> : <View className='code-sheet__qr-empty muted'>{failed ? t('没有取到会员码，点这里重试') : t('正在生成…')}</View>}
        </View>
        <View className='code-sheet__refresh' onClick={() => setRound((n) => n + 1)}>
          <Icon name='refresh' size={28} />
          <Text>{t('动态码')}{code ? ` · ${t('{{n}} 秒后自动刷新，点这里马上换', { n: secondsLeft(code.expires_at, now) })}` : ''}</Text>
        </View>
        {/* 网页演示没有相机：店员那边的模拟扫码要粘贴码值 */}
        {adapterMode === 'mock' && code && (
          <View
            className='btn btn--ghost btn--small'
            onClick={() =>
              clipboard
                .set(code.text)
                .then(() => toast(t('会员码已复制，请尽快粘贴')))
                .catch(() => toast(t('复制失败，请重试')))
            }
          >
            {t('复制会员码（演示用）')}
          </View>
        )}
        <View className='code-sheet__tip'>
          <Text>{t('结账、入桌登记、借还桌游时给店员扫。扫码只识别身份，扣款和入桌都要店员确认。每个码用过一次或到时间就失效。')}</Text>
        </View>
        <Text className='code-sheet__bright'>{t('打开时屏幕自动调亮')}</Text>
      </View>
    </View>
  )
}
