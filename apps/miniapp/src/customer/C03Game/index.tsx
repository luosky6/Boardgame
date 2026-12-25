import { dictLabel } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { confirm, nav, toast, track } from '@/adapters'
import { GameExpansions, GameHero, GameRules, GameStats, GameStock } from '@/components/GameBlocks'
import Icon from '@/components/Icon'
import RateStars, { STAR_WORDS } from '@/components/RateStars'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import { ratingText, shipText } from '@/services/arrival'
import { basic, type TitleRules } from '@/services/basic'
import { gam, library, placement, type CopyPublic, type TitleDetail } from '@/services/games'
import { modeFor } from '@/services/mode'
import { ops } from '@/services/ops'
import { placeWarnings } from '@/services/reasons'
import { openRules } from '@/services/rules'
import { scanAndOpen } from '@/services/scanOpen'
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
 * S16：即将到店的作品显示众筹 / 在路上提示，不显示在店状态；评分卡（平均分人数 ≥ 3 才显示、分布、我的评分，玩过才能打）。
 */
export default function C03Game() {
  const { t } = useT()
  const { params } = useRouter()
  usePageView('C-03', undefined, params.tag ? scanEntry(params.via) : 'direct')
  useScanOpen('C-03', 'game', !!params.tag, scanEntry(params.via))
  const [title, setTitle] = useState<TitleDetail>()
  const [box, setBox] = useState<CopyPublic>()
  const [error, setError] = useState('')
  const [seat, setSeat] = useState<MySeat | null>(null)
  const [busy, setBusy] = useState(false)
  const [warning, setWarning] = useState('')
  const [helper, setHelper] = useState<TitleRules>()
  const arrived = (title?.arrival_status ?? 'ARRIVED') === 'ARRIVED'

  useEffect(() => {
    const run = async () => {
      let id = params.id
      if (params.tag) {
        const s = await loadSession().catch(() => null)
        if (s?.staff && modeFor(s.staff) !== 'customer') {
          nav.redirect(`${ROUTES.staff.S06Copy}?tag=${encodeURIComponent(params.tag)}`)
          return
        }
        const copy = await call<CopyPublic>(`/api/v1/gam/tags/${encodeURIComponent(params.tag)}`)
        setBox(copy)
        id = copy.title_id
        if (s) setSeat(await ses.myCurrent().catch(() => null))
      }
      if (!id) return setError(t('链接不完整'))
      setTitle(await call<TitleDetail>(`/api/v1/gam/titles/${id}`))
      track.track('game_detail_view', { title_id: id, from: params.tag ? 'tag' : 'list' })
    }
    run().catch((e) => {
      if (e instanceof ApiError && e.status === 410) setError(t('这个标签已失效，请联系店员'))
      else if (e instanceof ApiError && e.status === 404) setError(t('没有找到这款桌游'))
      else setError(errorText(e))
    })
  }, [params.id, params.tag, t])

  // 问规则、规则教学：有规则资料的点亮，没有的标灰；还没入桌的点了先提示入桌
  useEffect(() => {
    if (!title?.id) return
    basic
      .title(title.id)
      .then(setHelper)
      .catch(() => undefined)
  }, [title?.id])
  const help = async (learn: boolean) => {
    if (!helper?.edition_id) return
    if (helper.can_ask) return openRules({ edition: helper.edition_id, learn })
    if (await confirm(t('入桌后可以使用'), t('店员登记入桌后，扫桌码确认，就能问规则和学怎么玩。现在扫桌码吗？'))) void scanAndOpen(false)
  }

  const placeMine = async () => {
    if (!box || !seat) return
    track.track('placement_start', { via: 'scan' })
    setBusy(true)
    try {
      const out = await placement.place(box.id, {})
      setBox({ ...box, status: out.item.status })
      // 扩展没有基础版：只提示、不拒绝（AC-09），留在本页显示提示
      if (out.warnings.length) setWarning(placeWarnings(out).join(t('；')))
      else {
        toast(t('已登记到 {{code}}', { code: seat.table_code }))
        nav.to(ROUTES.customer.C06Play)
      }
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const rate = async (stars: number) => {
    if (!title || busy) return
    if (!(await loadSession().catch(() => null))) return nav.to(ROUTES.customer.C15Login)
    setBusy(true)
    try {
      if (stars === title.my_rating) await library.unrate(title.id)
      else await library.rate(title.id, stars)
      track.track('title_rate', { title_id: title.id, stars: stars === title.my_rating ? 0 : stars })
      setTitle(await call<TitleDetail>(`/api/v1/gam/titles/${title.id}`))
      toast(stars === title.my_rating ? t('已撤销评分') : t('已打分，谢谢'))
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
        if (title.available_count === 0 && arrived) await ops.want(title.id).catch(() => undefined)
        toast(!arrived ? t('已加入想玩，到店上架时通知你') : title.available_count === 0 ? t('已加入想玩清单，有货时提醒你') : t('已加入想玩清单'))
      } else {
        await gam.unwish(title.id)
        toast(t('已移出想玩清单'))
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
          <Text>{t('你拿着的这盒 · {{status}}', { status: dictLabel('gam.copy_status', box.status) })}</Text>
          {box.edition_name && <Text className='muted'>{box.edition_name}</Text>}
        </View>
      )}
      {warning && (
        <View className='card'>
          <View>
            <Text>{t('已登记到 {{code}}。', { code: seat?.table_code })}</Text>
            <Text className='error'>{warning}</Text>
          </View>
          <Text className='btn btn--ghost btn--small' onClick={() => nav.to(ROUTES.customer.C06Play)}>
            {t('去游玩中心')}
          </Text>
        </View>
      )}
      {title && (
        <View>
          {!arrived && (
            <View className={`c03__upcoming ${title.arrival_status === 'IN_TRANSIT' ? 'c03__upcoming--transit' : ''}`}>
              <Icon name='calendar' size={40} />
              <View className='c03__upcoming-text'>
                <Text className='c03__upcoming-title'>{title.arrival_status === 'IN_TRANSIT' ? t('在路上 · 已发货，快到了') : shipText(title)}</Text>
                <Text className='c03__upcoming-note'>
                  {title.arrival_status === 'IN_TRANSIT' ? t('到店上架后就能借用。') : t('本店已参与众筹，到店上架后才能借用。发货时间以出版方为准。')}
                </Text>
              </View>
            </View>
          )}
          <GameStats title={title} />
          {arrived && <GameStock title={title} />}
          {helper?.enabled && (helper.edition_id || title.kind !== 'EXPANSION') && (
            <View className='c03__helper'>
              <View className={`btn ${helper.has_lesson ? 'btn--primary' : 'c03__off'}`} onClick={() => helper.has_lesson && void help(true)}>
                {t('规则教学')}
              </View>
              <View className={`btn ${helper.edition_id ? 'btn--soft' : 'c03__off'}`} onClick={() => void help(false)}>
                {t('问规则')}
              </View>
              {!helper.edition_id && <Text className='c03__helper-note'>{t('暂无规则资料，可请店员讲解')}</Text>}
            </View>
          )}
          {arrived && title.available_count === 0 && (
            <View className='note'>{t('这款现在没有在架的。点“想玩”加入清单，有人归还后提醒你，店里也会考虑补货。')}</View>
          )}
          {arrived && <RatingCard title={title} busy={busy} onRate={rate} />}
          <GameRules title={title} />
          <GameExpansions title={title} />
        </View>
      )}
      {!title && !error && <View className='center muted'>{t('加载中…')}</View>}
      {title && (
        <View className='bottom-bar c03__bar'>
          {!arrived ? (
            // 即将到店（定稿 C03Upcoming）：只有一个整宽主按钮，返回用页头
            <View
              className={`btn ${title.in_wishlist ? 'btn--soft' : 'btn--primary'} c03__main c03__main--wish ${busy ? 'btn--disabled' : ''}`}
              onClick={() => !busy && toggleWish()}
            >
              <Icon name='heart' size={36} />
              <Text>{title.in_wishlist ? t('已想玩 · 到店会通知你') : t('想玩，到店通知我')}</Text>
            </View>
          ) : (
          <>
          <View className={`c03__wish ${title.in_wishlist ? 'c03__wish--on' : ''}`} onClick={() => !busy && toggleWish()}>
            <Icon name='heart' size={36} />
            <Text>{title.in_wishlist ? t('已想玩') : arrived ? t('想玩') : t('想玩，到店通知我')}</Text>
          </View>
          {box && seat && placeable && !warning ? (
            <View className={`btn btn--primary c03__main ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && placeMine()}>
              {busy ? t('登记中…') : t('登记到我的桌 · {{code}}', { code: seat.table_code })}
            </View>
          ) : (
            <View className='btn btn--soft c03__main' onClick={() => nav.backOr(ROUTES.customer.C02Games)}>
              {t('返回桌游库')}
            </View>
          )}
          </>
          )}
        </View>
      )}
    </View>
  )
}

/** 评分（S16，定稿 C03Rating）：「我的评分」与「评分分布」两张卡；平均分（人数 ≥ 3）大号显示在分布卡标题旁；不显示谁打了几分 */
function RatingCard({ title, busy, onRate }: { title: TitleDetail; busy: boolean; onRate: (stars: number) => void }) {
  const { t } = useT()
  const r = title.rating ?? { avg: null, count: 0, dist: [0, 0, 0, 0, 0] }
  const dist = r.dist ?? [0, 0, 0, 0, 0]
  const total = Math.max(1, r.count ?? 0)
  const mine = title.my_rating ?? 0
  const hint = mine ? t('{{n}} 星 · {{word}}', { n: mine, word: t(STAR_WORDS[mine], { ctx: 'rating' }) }) : title.can_rate ? t('点星星打分') : t('玩过才能打分')
  return (
    <View>
      <View className='card c03-rate'>
        <View className='c03-rate__head'>
          <Text className='card__title'>{t('我的评分')}</Text>
          <Text className='c03-rate__hint'>{hint}</Text>
        </View>
        <RateStars value={mine} disabled={busy || !title.can_rate} onChange={onRate} />
        <Text className='c03-rate__hint'>{t('玩过才能打分，可以随时改；只显示平均分，不显示谁打了几分。')}</Text>
      </View>
      <View className='card c03-rate'>
        <View className='c03-rate__head'>
          <Text className='card__title'>{t('评分分布')}</Text>
          {r.avg != null ? (
            <View className='c03-rate__avg'>
              <Text className='c03-rate__avg-num'>{r.avg.toFixed(1)}</Text>
              <Text className='c03-rate__hint'>{t('/ 5 · {{n}} 人评分', { n: r.count })}</Text>
            </View>
          ) : (
            <Text className='c03-rate__hint'>{ratingText(r)}</Text>
          )}
        </View>
        {[5, 4, 3, 2, 1].map((k) => (
          <View key={k} className='c03-dist'>
            <Text className='c03-dist__k'>{t('{{n}} 星', { n: k })}</Text>
            <View className='c03-dist__bar'>
              <View className='c03-dist__fill' style={{ width: `${(dist[k - 1] / total) * 100}%` }} />
            </View>
            <Text className='c03-dist__n'>{dist[k - 1]}</Text>
          </View>
        ))}
      </View>
    </View>
  )
}
