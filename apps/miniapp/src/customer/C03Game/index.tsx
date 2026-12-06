import { Button, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav, toast } from '@/adapters'
import { GameAvailability, GameBasics, GameExpansions, GameHeader, GameRules } from '@/components/GameBlocks'
import { ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import { COPY_STATUS, placement, type CopyPublic, type TitleDetail } from '@/services/games'
import { modeFor } from '@/services/mode'
import { ses, type MySeat } from '@/services/ses'
import { loadSession } from '@/services/session'

/**
 * C-03 桌游详情。参数 id（作品）或 tag（碰盒子 NFC / 扫盒子码，Nginx 从 /g/<令牌> 跳来）。
 * 带 tag 且当前是店员模式时转到 S-06 库存详情（IA §1）。不需要登录；只打开页面，不触发任何操作。
 * S6：带 tag 且我在计时时显示"登记到我的桌"，点按后才登记（硬性规则 7）。
 */
export default function C03Game() {
  const { params } = useRouter()
  const [title, setTitle] = useState<TitleDetail>()
  const [box, setBox] = useState<CopyPublic>()
  const [error, setError] = useState('')
  const [seat, setSeat] = useState<MySeat | null>(null)
  const [busy, setBusy] = useState(false)
  const [warning, setWarning] = useState('')

  useEffect(() => {
    const run = async () => {
      let id = params.id
      if (params.tag) {
        const s = await loadSession().catch(() => null)
        if (s?.staff && modeFor(true) === 'staff') {
          nav.redirect(`${ROUTES.staff.S06Copy}?tag=${encodeURIComponent(params.tag)}`)
          return
        }
        const copy = await call<CopyPublic>(`/api/v1/gam/tags/${encodeURIComponent(params.tag)}`)
        setBox(copy)
        id = copy.title_id
        if (s) setSeat(await ses.myCurrent().catch(() => null))
      }
      if (!id) return setError('链接不完整')
      setTitle(await call<TitleDetail>(`/api/v1/gam/titles/${id}`))
    }
    run().catch((e) => {
      if (e instanceof ApiError && e.status === 410) setError('这个标签已失效，请联系店员')
      else if (e instanceof ApiError && e.status === 404) setError('没有找到这款桌游')
      else setError(errorText(e))
    })
  }, [params.id, params.tag])

  const placeMine = async () => {
    if (!box || !seat) return
    setBusy(true)
    try {
      const out = await placement.place(box.id, {})
      setBox({ ...box, status: out.item.status })
      // 扩展没有基础版：只提示、不拒绝（AC-09），留在本页显示提示
      if (out.warnings.length) setWarning(out.warnings.join('；'))
      else {
        toast(`已登记到 ${seat.table_code}`)
        nav.to(ROUTES.customer.C06Play)
      }
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const placeable = box && ['ON_SHELF', 'ON_TABLE', 'TO_RESHELVE'].includes(box.status)

  return (
    <View className='page'>
      {error && (
        <View className='card center'>
          <Text className='error'>{error}</Text>
        </View>
      )}
      {box && (
        <View className='muted'>
          <Text>
            你拿着的是 {box.code}（{box.edition_name}） · {COPY_STATUS[box.status]}
          </Text>
        </View>
      )}
      {box && seat && placeable && !warning && (
        <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={placeMine}>
          登记到我的桌（{seat.table_code}）
        </Button>
      )}
      {warning && (
        <View className='card'>
          <View>
            <Text>已登记到 {seat?.table_code}。</Text>
            <Text className='error'>{warning}</Text>
          </View>
          <Button size='mini' onClick={() => nav.to(ROUTES.customer.C06Play)}>
            去游玩中心
          </Button>
        </View>
      )}
      {title && (
        <View>
          <GameHeader title={title} />
          <GameBasics title={title} />
          <GameRules title={title} />
          <GameExpansions title={title} />
          <GameAvailability title={title} />
        </View>
      )}
      <Button size='mini' onClick={() => nav.backOr(ROUTES.customer.C02Games)}>
        返回
      </Button>
    </View>
  )
}
