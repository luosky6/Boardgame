import { Button, Input, Text, View } from '@tarojs/components'
import { useState } from 'react'
import { scan, toast } from '@/adapters'
import { useT } from '@/i18n'
import TabBar from '@/components/TabBar'
import { usePageView } from '@/hooks/usePageView'
import { useSession } from '@/hooks/useSession'
import { MANAGER_TABS, ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { manager } from '@/services/manager'
import { mbr, type MemberPanel } from '@/services/mbr'
import { membershipStateText } from '@/services/memberText'
import { yuan } from '@/services/money'
import { openAdmin } from '@/services/mode'
import './index.scss'

/**
 * M-03 会员查询（S20）：输入用户编号或扫顾客会员码，只读显示会员面板（会员卡、储值、学生资格）。
 * 调整储值、停用会员卡等操作到电脑后台做。不显示手机号。
 */
export default function M03Members() {
  usePageView('M-03')
  const { t } = useT()
  useSession({ staff: true, manager: true })
  const [text, setText] = useState('')
  const [panel, setPanel] = useState<MemberPanel>()
  const [busy, setBusy] = useState(false)

  // 手输的是用户编号（U 开头），扫到的是会员码
  const lookup = async (value = text, scanned = false) => {
    if (!value.trim()) return
    setBusy(true)
    try {
      setPanel(await (scanned ? mbr.lookup(value.trim()) : manager.member(value.trim().toUpperCase())))
    } catch (e) {
      setPanel(undefined)
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const scanCode = async () => {
    const res = await scan.scan()
    if (res) lookup(res.value, true)
  }

  return (
    <View className='page page--with-bar m03'>
      <Text className='page__title'>{t('会员')}</Text>
      <View className='m03-search'>
        <Input className='m03-search__input' placeholder={t('用户编号，如 U000123')} value={text} confirmType='search' onInput={(e) => setText(e.detail.value)} onConfirm={() => lookup()} />
        <Button size='mini' type='primary' loading={busy || undefined} disabled={busy || !text.trim() || undefined} onClick={() => lookup()}>
          {t('查询')}
        </Button>
        <Button size='mini' onClick={scanCode}>
          {t('扫码')}
        </Button>
      </View>
      {!panel && <Text className='muted m03-hint'>{t('输入顾客的用户编号，或扫顾客出示的会员码。')}</Text>}
      {panel && (
        <>
          <View className='id-hero'>
            <Text className='id-hero__avatar'>{(panel.nickname || panel.user_code).slice(0, 1)}</Text>
            <Text className='id-hero__name'>{panel.nickname || panel.user_code}</Text>
            <Text className='muted'>{panel.user_code}</Text>
          </View>
          <View className='card'>
            <Text className='sec__title'>{t('储值')}</Text>
            <View className='kv'>
              <Text className='kv__k'>{t('余额')}</Text>
              <Text className='kv__v'>{yuan(panel.wallet.total_fen)}</Text>
            </View>
            <View className='kv'>
              <Text className='kv__k'>{t('其中本金 / 赠送')}</Text>
              <Text className='kv__v'>
                {yuan(panel.wallet.principal_fen)} / {yuan(panel.wallet.bonus_fen)}
              </Text>
            </View>
            <View className='kv'>
              <Text className='kv__k'>{t('学生资格')}</Text>
              <Text className='kv__v'>{panel.student.valid ? t('有效至 {{date}}', { date: panel.student.valid_to }) : t('无')}</Text>
            </View>
          </View>
          <View className='card'>
            <Text className='sec__title'>{t('会员卡')}</Text>
            {panel.memberships.length === 0 && <Text className='muted'>{t('没有会员卡')}</Text>}
            {panel.memberships.map((m) => (
              <View key={m.id} className='kv'>
                <Text className='kv__k'>{m.product_name}</Text>
                <Text className='kv__v'>
                  {t('{{state}} · 至 {{date}}', { state: membershipStateText(m.state), date: m.valid_to_day })}
                </Text>
              </View>
            ))}
          </View>
          <Text className='m03-more' onClick={() => openAdmin('members')}>
            {t('调整储值、停用会员卡等到电脑后台 ›')}
          </Text>
        </>
      )}
      <TabBar tabs={MANAGER_TABS} current={ROUTES.manager.M03Members} />
    </View>
  )
}
