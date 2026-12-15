import { Button, Input, Text, View } from '@tarojs/components'
import { useState } from 'react'
import { confirm, toast } from '@/adapters'
import { N_, useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { errorText } from '@/services/api'
import { mbr, type StaffRedemption } from '@/services/mbr'
import { clockText, dayText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'

const STATUS: Record<string, string> = { PENDING: N_('待领取'), USED: N_('已领取'), CANCELLED: N_('已取消'), EXPIRED: N_('已过期'), ISSUED: N_('已发券') }

/** S-17 积分兑换核销（S18，MBR-11）：输入顾客出示的 6 位兑换码 → 核对商品和顾客 → 确认出货。需要 mbr.points.redeem。 */
export default function S17Redeem() {
  usePageView('S-17')
  const { t } = useT()
  const { can } = useSession({ staff: true })
  const [code, setCode] = useState('')
  const [found, setFound] = useState<StaffRedemption>()
  const [busy, setBusy] = useState(false)

  if (!can('mbr.points.redeem')) return <View className='page card muted'>{t('没有核销兑换单的权限')}</View>

  const lookup = async () => {
    const c = code.trim()
    if (!/^\d{6}$/.test(c)) return toast(t('兑换码是 6 位数字'))
    setBusy(true)
    try {
      setFound(await mbr.redemptionByCode(c))
    } catch (e) {
      setFound(undefined)
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const use = async () => {
    if (!found) return
    if (!(await confirm(t('确认核销'), t('把「{{name}}」交给顾客，并核销这张兑换单？', { name: found.name })))) return
    setBusy(true)
    try {
      setFound(await mbr.useRedemption(found.id))
      toast(t('已核销'))
      setCode('')
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <View className='page'>
      <View className='card'>
        <Text className='card__title'>{t('兑换码')}</Text>
        <Input className='field' type='number' maxlength={6} placeholder={t('顾客在"我的积分"里出示的 6 位数字')} value={code} onInput={(e) => setCode(e.detail.value)} onConfirm={lookup} />
        <Button type='primary' loading={busy || undefined} disabled={busy || code.length !== 6 || undefined} onClick={lookup}>
          {t('查询')}
        </Button>
      </View>
      {found && (
        <View className='card'>
          <View className='row'>
            <Text className='card__title'>{found.name}</Text>
            <Text className={`tag ${found.status === 'PENDING' ? 'tag--brand' : found.status === 'USED' ? 'tag--success' : ''}`}>{STATUS[found.status] ? t(STATUS[found.status]) : found.status}</Text>
          </View>
          <View className='row'>
            <Text className='muted'>{t('顾客')}</Text>
            <Text>
              {found.user_nickname || t('（未填昵称）')} · {found.user_code ?? '—'}
            </Text>
          </View>
          <View className='row'>
            <Text className='muted'>{t('兑换时间')}</Text>
            <Text>
              {dayText(found.created_at)} {clockText(found.created_at)} · {t('{{n}} 积分', { n: found.cost })}
            </Text>
          </View>
          {found.expires_at && found.status === 'PENDING' && (
            <View className='row'>
              <Text className='muted'>{t('领取截止')}</Text>
              <Text>
                {dayText(found.expires_at)} {clockText(found.expires_at)}
              </Text>
            </View>
          )}
          {found.status === 'PENDING' && (
            <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={use}>
              {t('确认出货并核销')}
            </Button>
          )}
        </View>
      )}
      <Text className='muted'>{t('核销后不能撤销；顾客取消或过期未领的兑换单，积分会自动退回。')}</Text>
    </View>
  )
}
