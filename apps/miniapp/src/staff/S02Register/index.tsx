import { Button, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useState } from 'react'
import { nav, scan, toast } from '@/adapters'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { ses } from '@/services/ses'

const MAX = 30

/**
 * S-02 入桌登记（S4 spec §4.2）：选人数，可选扫会员码（只记录，提交时一起绑定），确认后计时开始。
 * 空桌登记即锁桌；人数超过建议容量只提示不拒绝。
 */
export default function S02Register() {
  const { params } = useRouter()
  const tableId = params.table_id ?? ''
  const code = params.code ?? ''
  const capacity = Number(params.capacity ?? 0)
  const { can } = useSession({ staff: true })
  const [count, setCount] = useState(Math.max(1, Math.min(capacity || 1, 4)))
  const [codes, setCodes] = useState<string[]>([])
  const [busy, setBusy] = useState(false)

  const scanCode = async () => {
    if (codes.length >= count) return toast('会员码数量不能超过人数')
    const res = await scan.scan()
    if (!res) return
    if (codes.includes(res.value)) return toast('这张会员码已扫过')
    setCodes([...codes, res.value])
  }

  const submit = async () => {
    setBusy(true)
    try {
      const out = await ses.register(tableId, count, codes)
      toast(out.over_capacity ? `已登记，超过建议人数 ${out.capacity}` : `已登记 ${count} 位`)
      nav.redirect(`${ROUTES.staff.S03Session}?id=${out.id}`)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <View className='page'>
      <Text className='page__title'>{code} 入桌登记</Text>
      <View className='card'>
        <View className='row'>
          <Text>人数</Text>
          <View className='row'>
            <Button size='mini' onClick={() => setCount(Math.max(1, count - 1))}>
              −
            </Button>
            <Text>{count}</Text>
            <Button size='mini' onClick={() => setCount(Math.min(MAX, count + 1))}>
              +
            </Button>
          </View>
        </View>
        {capacity > 0 && count > capacity && <Text className='error'>超过建议人数 {capacity}，仍可登记</Text>}
        <Text className='muted'>计时从确认登记时开始；访客编号由系统生成。</Text>
      </View>
      <View className='card'>
        <View className='row'>
          <Text>会员码（可选）已扫 {codes.length} 张</Text>
          {can('ses.seat.bind') && (
            <Button size='mini' onClick={scanCode}>
              扫会员码
            </Button>
          )}
        </View>
        {codes.length > 0 && (
          <Button size='mini' onClick={() => setCodes([])}>
            清空
          </Button>
        )}
        <Text className='muted'>没有会员码的玩家以访客编号计时，之后可以扫码或由顾客自己绑定。</Text>
      </View>
      <View className='actions'>
        <Button type='primary' loading={busy || undefined} disabled={(busy || !tableId) || undefined} onClick={submit}>
          确认登记 {count} 位
        </Button>
        <Button onClick={() => nav.backOr(ROUTES.staff.S01Tables)}>返回</Button>
      </View>
    </View>
  )
}
