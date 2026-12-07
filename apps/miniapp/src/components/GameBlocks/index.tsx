import { Image, Text, View } from '@tarojs/components'
import { clipboard, nav, toast } from '@/adapters'
import { ROUTES } from '@/routes'
import { players, stars, type TitleDetail } from '@/services/games'
import './index.scss'

/**
 * C-03 桌游详情的区块（IA §4 的顺序；S14c 定稿）。每个区块是独立组件，后续切片按需插入。
 * 顾客端只显示数量，不显示作品、版本、实体编号（S14c）。
 */
interface Props {
  title: TitleDetail
}

/** 头图：封面模糊铺底 + 清晰封面 + 名称、别名、店员标签 */
export function GameHero({ title }: Props) {
  return (
    <View className='game-hero'>
      {title.cover_url && <Image className='game-hero__bg' src={title.cover_url} mode='aspectFill' />}
      <View className='game-hero__inner'>
        {title.cover_url ? (
          <Image className='game-hero__cover' src={title.cover_url} mode='aspectFill' lazyLoad />
        ) : (
          <View className='game-hero__cover game-hero__cover--empty'>{title.name.slice(0, 1)}</View>
        )}
        <View className='game-hero__text'>
          <Text className='game-hero__name'>{title.name}</Text>
          {(title.kind === 'EXPANSION' || title.aliases.length > 0) && (
            <Text className='game-hero__sub'>
              {title.kind === 'EXPANSION' ? '扩展' : ''}
              {title.kind === 'EXPANSION' && title.aliases.length ? ' · ' : ''}
              {title.aliases.join(' / ')}
            </Text>
          )}
          {title.staff_tags.length > 0 && (
            <View className='game-hero__tags'>
              {title.staff_tags.map((t) => (
                <Text key={t} className='tag tag--brand'>
                  {t}
                </Text>
              ))}
            </View>
          )}
        </View>
      </View>
    </View>
  )
}

/** 三格数据：人数、时长、难度；机制在下方一行 */
export function GameStats({ title }: Props) {
  return (
    <View className='card'>
      <View className='game-stats'>
        <View className='game-stats__cell'>
          <Text className='game-stats__value'>{players(title)}</Text>
          <Text className='muted'>人数</Text>
        </View>
        <View className='game-stats__cell'>
          <Text className='game-stats__value'>{title.duration_min} 分钟</Text>
          <Text className='muted'>时长</Text>
        </View>
        <View className='game-stats__cell'>
          <Text className='game-stats__value'>{stars(title.difficulty)}</Text>
          <Text className='muted'>难度</Text>
        </View>
      </View>
      {title.mechanics.length > 0 && (
        <View className='chips'>
          {title.mechanics.map((m) => (
            <Text key={m} className='chip chip--tag'>
              {m}
            </Text>
          ))}
        </View>
      )}
    </View>
  )
}

/** 在店状态：几盒在架、几盒在桌（只给数量，不给编号） */
export function GameStock({ title }: Props) {
  return (
    <View className='card'>
      <View className='row'>
        <Text className='card__title'>在店状态</Text>
        <Text className={`tag ${title.available_count > 0 ? 'tag--success' : ''}`}>
          {title.available_count > 0 ? `${title.available_count} 盒可用` : '暂无可用'}
        </Text>
      </View>
      <View className='game-stock'>
        <View className='game-stock__cell'>
          <Text className='game-stock__num'>{title.available_count}</Text>
          <Text className='muted'>在架（盒）</Text>
        </View>
        <View className='game-stock__cell'>
          <Text className='game-stock__num'>{title.on_table_count}</Text>
          <Text className='muted'>正在桌上玩（盒）</Text>
        </View>
      </View>
      {title.editions.length > 0 && <View className='muted'>版本：{title.editions.map((e) => `${e.name}（${e.language}）`).join('、')}</View>}
    </View>
  )
}

export function GameRules({ title }: Props) {
  if (!title.rules_summary && title.tutorial_links.length === 0) return null
  return (
    <View className='card'>
      <Text className='card__title'>规则简介</Text>
      {title.rules_summary && (
        <View className='game-rules'>
          <Text>{title.rules_summary}</Text>
        </View>
      )}
      {title.tutorial_links.map((l) => (
        // 小程序不能直接打开外部网页，统一复制链接
        <View key={l.url} className='row' onClick={() => clipboard.set(l.url).then(() => toast('链接已复制'))}>
          <Text>教学：{l.title}</Text>
          <Text className='muted'>复制链接</Text>
        </View>
      ))}
    </View>
  )
}

/** 扩展与基础作品（版本之间的兼容关系只在店员端显示） */
export function GameExpansions({ title }: Props) {
  const open = (id: string) => nav.to(`${ROUTES.customer.C03Game}?id=${id}`)
  if (!title.base && title.expansions.length === 0) return null
  return (
    <View className='card'>
      <Text className='card__title'>扩展与基础作品</Text>
      {title.base && (
        <View className='row game-link' onClick={() => open(title.base!.id)}>
          <Text>基础作品：{title.base.name}</Text>
          <Text className='muted'>›</Text>
        </View>
      )}
      {title.expansions.map((e) => (
        <View key={e.id} className='row game-link' onClick={() => open(e.id)}>
          <Text>扩展：{e.name}</Text>
          <Text className='muted'>›</Text>
        </View>
      ))}
    </View>
  )
}
