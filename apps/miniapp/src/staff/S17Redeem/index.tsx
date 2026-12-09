import { Button, Input, Text, View } from '@tarojs/components'
import { useState } from 'react'
import { confirm, toast } from '@/adapters'
import { useSession } from '@/hooks/useSession'
import { errorText } from '@/services/api'
import { mbr, type StaffRedemption } from '@/services/mbr'
import { clockText, dayText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'

const STATUS: Record<string, string> = { PENDING: '待领取', USED: '已领取', CANCELLED: '已取消', EXPIRED: '已过期', ISSUED: '已发券' }

/** S-17 积分兑换核销（S18，MBR-11）：输入顾客出示的 6 位兑换码 → 核对商品和顾客 → 确认出货。需要 mbr.points.redeem。 */
export default function S17Redeem() {
  usePageView('S-17')
  const { can } = useSession({ staff: true })
  const [code, setCode] = useState('')
  const [found, setFound] = useState<StaffRedemption>()
  const [busy, setBusy] = useState(false)

  if (!can('mbr.points.redeem')) return <View className='page card muted'>没有核销兑换单的权限</View>

  const lookup = async () => {
    const c = code.trim()
    if (!/^\d{6}$/.test(c)) return toast('兑换码是 6 位数字')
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
    if (!(await confirm('确认核销', `把「${found.name}」交给顾客，并核销这张兑换单？`))) return
    setBusy(true)
    try {
      setFound(await mbr.useRedemption(found.id))
      toast('已核销')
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
        <Text className='card__title'>兑换码</Text>
        <Input className='field' type='number' maxlength={6} placeholder='顾客在"我的积分"里出示的 6 位数字' value={code} onInput={(e) => setCode(e.detail.value)} onConfirm={lookup} />
        <Button type='primary' loading={busy || undefined} disabled={busy || code.length !== 6 || undefined} onClick={lookup}>
          查询
        </Button>
      </View>
      {found && (
        <View className='card'>
          <View className='row'>
            <Text className='card__title'>{found.name}</Text>
            <Text className={`tag ${found.status === 'PENDING' ? 'tag--brand' : found.status === 'USED' ? 'tag--success' : ''}`}>{STATUS[found.status] ?? found.status}</Text>
          </View>
          <View className='row'>
            <Text className='muted'>顾客</Text>
            <Text>
              {found.user_nickname || '（未填昵称）'} · {found.user_code ?? '—'}
            </Text>
          </View>
          <View className='row'>
            <Text className='muted'>兑换时间</Text>
            <Text>
              {dayText(found.created_at)} {clockText(found.created_at)} · {found.cost} 积分
            </Text>
          </View>
          {found.expires_at && found.status === 'PENDING' && (
            <View className='row'>
              <Text className='muted'>领取截止</Text>
              <Text>
                {dayText(found.expires_at)} {clockText(found.expires_at)}
              </Text>
            </View>
          )}
          {found.status === 'PENDING' && (
            <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={use}>
              确认出货并核销
            </Button>
          )}
        </View>
      )}
      <Text className='muted'>核销后不能撤销；顾客取消或过期未领的兑换单，积分会自动退回。</Text>
    </View>
  )
}
