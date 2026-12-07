import { Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav, toast, track } from '@/adapters'
import { GameExpansions, GameHero, GameRules, GameStats, GameStock } from '@/components/GameBlocks'
import { ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import { COPY_STATUS, gam, placement, type CopyPublic, type TitleDetail } from '@/services/games'
import { modeFor } from '@/services/mode'
import { ops } from '@/services/ops'
import { ses, type MySeat } from '@/services/ses'
import { loadSession } from '@/services/session'
import { usePageView } from '@/hooks/usePageView'
import { scanEntry, useScanOpen } from '@/hooks/useScanOpen'
import './index.scss'

/**
 * C-03 桌游详情。参数 id（作品）或 tag（碰盒子 NFC / 扫盒子码，Nginx 从 /g/<令牌> 跳来）。
 * 带 tag 且当前是店员模式时转到 S-06 库存详情（IA §1）。不需要登录；只打开页面，不触发任何操作。
 * S6：带 tag 且我在计时时显示"登记到我的桌"，点按后才登记（硬性规则 7）。
 * S8b：没有在架库存时显示"想玩"，点后记一条未满足需求（同一天同一款只记一次；需要登录）。
 * S10b：所有作品都能加入 / 移出想玩清单（C-04）；没有在架库存时加入的同时照旧记未满足需求。
 * S14c：头图 + 三格数据 + 在店状态（在架 / 在桌盒数，不显示编号）；底部固定"想玩"与"登记到我的桌"。
 */
export default function C03Game() {
  const { params } = useRouter()
  usePageView('C-03', undefined, params.tag ? scanEntry(params.via) : 'direct')
  useScanOpen('C-03', 'game', !!params.tag, scanEntry(params.via))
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
      track.track('game_detail_view', { title_id: id, from: params.tag ? 'tag' : 'list' })
    }
    run().catch((e) => {
      if (e instanceof ApiError && e.status === 410) setError('这个标签已失效，请联系店员')
      else if (e instanceof ApiError && e.status === 404) setError('没有找到这款桌游')
      else setError(errorText(e))
    })
  }, [params.id, params.tag])

  const placeMine = async () => {
    if (!box || !seat) return
    track.track('placement_start', { via: 'scan' })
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
  const toggleWish = async () => {
    if (!title) return
    if (!(await loadSession().catch(() => null))) return nav.to(ROUTES.customer.C15Login)
    const on = !title.in_wishlist
    setBusy(true)
    track.track('wishlist_toggle', { title_id: title.id, on })
    try {
      if (on) {
        await gam.wish(title.id)
        // 没有在架库存：同时记一条未满足需求（S8b，同一天同一款只记一次）
        if (title.available_count === 0) await ops.want(title.id).catch(() => undefined)
        toast(title.available_count === 0 ? '已加入想玩清单，有货时提醒你' : '已加入想玩清单')
      } else {
        await gam.unwish(title.id)
        toast('已移出想玩清单')
      }
      setTitle({ ...title, in_wishlist: on })
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const placeable = box && ['ON_SHELF', 'ON_TABLE', 'TO_RESHELVE'].includes(box.status)

  return (
    <View className={`page c03 ${title ? 'page--with-bar' : ''}`}>
      {error && (
        <View className='card center'>
          <Text className='error'>{error}</Text>
        </View>
      )}
      {title && <GameHero title={title} />}
      {box && (
        <View className='c03__box'>
          <Text>你拿着的这盒 · {COPY_STATUS[box.status]}</Text>
          {box.edition_name && <Text className='muted'>{box.edition_name}</Text>}
        </View>
      )}
      {warning && (
        <View className='card'>
          <View>
            <Text>已登记到 {seat?.table_code}。</Text>
            <Text className='error'>{warning}</Text>
          </View>
          <Text className='btn btn--ghost btn--small' onClick={() => nav.to(ROUTES.customer.C06Play)}>
            去游玩中心
          </Text>
        </View>
      )}
      {title && (
        <View>
          <GameStats title={title} />
          <GameStock title={title} />
          {title.available_count === 0 && (
            <View className='note'>这款现在没有在架的。点“想玩”加入清单，有人归还后提醒你，店里也会考虑补货。</View>
          )}
          <GameRules title={title} />
          <GameExpansions title={title} />
        </View>
      )}
      {!title && !error && <View className='center muted'>加载中…</View>}
      {title && (
        <View className='bottom-bar c03__bar'>
          <View className={`c03__wish ${title.in_wishlist ? 'c03__wish--on' : ''}`} onClick={() => !busy && toggleWish()}>
            <Text className='c03__heart'>{title.in_wishlist ? '♥' : '♡'}</Text>
            <Text>{title.in_wishlist ? '已想玩' : '想玩'}</Text>
          </View>
          {box && seat && placeable && !warning ? (
            <View className={`btn btn--primary c03__main ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && placeMine()}>
              {busy ? '登记中…' : `登记到我的桌（${seat.table_code}）`}
            </View>
          ) : (
            <View className='btn btn--soft c03__main' onClick={() => nav.backOr(ROUTES.customer.C02Games)}>
              返回桌游库
            </View>
          )}
        </View>
      )}
    </View>
  )
}
