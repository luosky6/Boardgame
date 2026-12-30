import { dictLabel } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { layout } from '@/adapters'
import Elapsed from '@/components/Elapsed'
import Icon from '@/components/Icon'
import { useT } from '@/i18n'
import { isNewSeat, seatName, type BoardSeat, type BoardTable as Table } from '@/services/ses'
import { tableTone } from '@/services/staffMap'
import { clockText, shadeLevels } from '@/services/timer'
import './index.scss'

interface Props {
  table: Table
  offset: number
  selectedIds: string[]
  /** 平面图里按地图位置绝对定位（设计稿单位，固定高度）；不给就是列表里的卡片 */
  box?: { x: number; y: number; w: number; h: number; round: boolean }
  focus?: boolean
  canPlus: boolean
  onTap: () => void
  onSeat: (s: BoardSeat) => void
  onSeatLong: (s: BoardSeat, e: unknown) => void
  onPlus: () => void
  /** 列表视图里桌卡底部的附加内容（停用 / 恢复） */
  children?: React.ReactNode
}

/**
 * 一张桌（S14d；平面图、列表共用）：桌号、人数 / 容量、玩家标记（绑定昵称 / 访客编号，越早越深，红点 = 新登记或新绑定，选中为深色）、
 * 最早计时、预定提示；边框颜色表示状态。保留 `tb-<桌>` 的 id 供拖动换桌和冒烟测试定位。
 */
export default function BoardTable({ table: tbl, offset, selectedIds, box, focus, canPlus, onTap, onSeat, onSeatLong, onPlus, children }: Props) {
  const { t } = useT()
  const tone = tableTone(tbl)
  const shades = shadeLevels(tbl.seats.map((s) => s.started_at))
  const style = box
    ? { left: layout.px(box.x), top: layout.px(box.y), width: layout.px(box.w), height: layout.px(box.h), position: 'absolute' as const }
    : undefined
  return (
    <View
      id={`tb-${tbl.table_id}`}
      className={`board-table board-table--${tone} ${tbl.session_id ? 'board-table--busy' : ''} ${box ? 'board-table--placed' : ''} ${box?.round ? 'board-table--round' : ''} ${focus ? 'board-table--focus' : ''}`}
      style={style}
      onClick={onTap}
    >
      <View className='board-table__head'>
        <Text className='board-table__code'>{tbl.short_code}</Text>
        <Text className='board-table__count'>
          {['free', 'held', 'off'].includes(tone) && !tbl.seats.length ? dictLabel('str.floor_status', tone.toUpperCase()) : `${tbl.seats.length}/${tbl.capacity}${tbl.over_capacity ? ` ${t('超')}` : ''}`}
        </Text>
      </View>
      {tbl.seats.length > 0 && (
        <View className='board-seats'>
          {tbl.seats.map((s, i) => {
            const chosen = selectedIds.includes(s.id)
            return (
              <View
                key={s.id}
                className={`seat seat--shade-${shades[i]} ${chosen ? 'seat--chosen' : ''} ${s.bound ? 'seat--bound' : ''} ${s.status === 'QUOTED' ? 'seat--quoted' : ''}`}
                onClick={(e) => (e.stopPropagation(), onSeat(s))}
                onLongPress={(e) => onSeatLong(s, e)}
              >
                <Text>{seatName(s)}</Text>
                {s.status === 'QUOTED' && <Text className='seat__note'>{t('结账中')}</Text>}
                {s.note && <Text className='seat__note'>{s.note}</Text>}
                {tbl.session_id && isNewSeat(tbl.session_id, s) && <Text className='seat__new' />}
              </View>
            )
          })}
        </View>
      )}
      <View className='board-table__foot'>
        {tbl.locked_at && (
          <View className='board-table__timer'>
            <Icon name='clock' size={20} />
            <Elapsed className='board-table__time' startedAt={tbl.locked_at} offset={offset} />
          </View>
        )}
        {!tbl.session_id && tbl.held && (
          <Text className='board-table__held'>
            {t('已预定 {{time}} · {{n}} 人', { time: clockText(tbl.held.start_at), n: tbl.held.party_size })}
          </Text>
        )}
        {tone === 'off' && <Text className='board-table__held'>{t('停用中')}</Text>}
        {canPlus && tone !== 'free' && (
          <Text className='board-table__plus' onClick={(e) => (e.stopPropagation(), onPlus())}>
            {t('+1 计时')}
          </Text>
        )}
      </View>
      {canPlus && tone === 'free' && (
        <View className='board-table__enter-wrap'>
          <Text className='board-table__enter' onClick={(e) => (e.stopPropagation(), onPlus())}>
            {t('+1 计时')}
          </Text>
          <Text className='board-table__register'>{t('多人登记')}</Text>
        </View>
      )}
      {children}
    </View>
  )
}
