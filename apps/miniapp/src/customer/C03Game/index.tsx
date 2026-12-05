import { Button, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import { GameAvailability, GameBasics, GameExpansions, GameHeader, GameRules } from '@/components/GameBlocks'
import { ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import type { CopyPublic, TitleDetail } from '@/services/games'
import { modeFor } from '@/services/mode'
import { loadSession } from '@/services/session'

/**
 * C-03 桌游详情。参数 id（作品）或 tag（碰盒子 NFC / 扫盒子码，Nginx 从 /g/<令牌> 跳来）。
 * 带 tag 且当前是店员模式时转到 S-06 库存详情（IA §1）。不需要登录；只打开页面，不触发任何操作。
 */
export default function C03Game() {
  const { params } = useRouter()
  const [title, setTitle] = useState<TitleDetail>()
  const [box, setBox] = useState<CopyPublic>()
  const [error, setError] = useState('')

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
            你拿着的是 {box.code}（{box.edition_name}）
          </Text>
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
