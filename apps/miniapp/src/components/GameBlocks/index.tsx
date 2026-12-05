import { Image, Text, View } from '@tarojs/components'
import { clipboard, nav, toast } from '@/adapters'
import { ROUTES } from '@/routes'
import { players, stars, type TitleDetail } from '@/services/games'
import './index.scss'

/**
 * C-03 桌游详情的区块（IA §4 的顺序）。每个区块是独立组件，后续切片按需插入
 * （S6：想玩、每盒位置；S10：我的游玩记录）。
 */
interface Props {
  title: TitleDetail
}

export function GameHeader({ title }: Props) {
  return (
    <View className='card'>
      {title.cover_url && <Image className='game-cover' src={title.cover_url} mode='aspectFit' lazyLoad />}
      <View className='page__title'>
        <Text>{title.name}</Text>
      </View>
      <View className='muted'>
        <Text>
          {title.code}
          {title.kind === 'EXPANSION' ? ' · 扩展' : ''}
          {title.aliases.length ? ` · ${title.aliases.join(' / ')}` : ''}
        </Text>
      </View>
      {title.staff_tags.length > 0 && (
        <View className='chips'>
          {title.staff_tags.map((t) => (
            <Text key={t} className='chip chip--tag'>
              {t}
            </Text>
          ))}
        </View>
      )}
    </View>
  )
}

export function GameBasics({ title }: Props) {
  return (
    <View className='card'>
      <View className='card__title'>
        <Text>基础信息</Text>
      </View>
      <View className='row'>
        <Text>人数</Text>
        <Text>{players(title)}</Text>
      </View>
      <View className='row'>
        <Text>时长</Text>
        <Text>约 {title.duration_min} 分钟</Text>
      </View>
      <View className='row'>
        <Text>难度</Text>
        <Text>{stars(title.difficulty)}</Text>
      </View>
      {title.mechanics.length > 0 && (
        <View className='row'>
          <Text>机制</Text>
          <Text>{title.mechanics.join('、')}</Text>
        </View>
      )}
    </View>
  )
}

export function GameRules({ title }: Props) {
  if (!title.rules_summary && title.tutorial_links.length === 0) return null
  return (
    <View className='card'>
      <View className='card__title'>
        <Text>规则简介</Text>
      </View>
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

export function GameExpansions({ title }: Props) {
  const open = (id: string) => nav.to(`${ROUTES.customer.C03Game}?id=${id}`)
  if (!title.base && title.expansions.length === 0 && title.relations.length === 0) return null
  return (
    <View className='card'>
      <View className='card__title'>
        <Text>扩展与兼容</Text>
      </View>
      {title.base && (
        <View className='row' onClick={() => open(title.base!.id)}>
          <Text>基础作品：{title.base.name}</Text>
          <Text className='muted'>›</Text>
        </View>
      )}
      {title.expansions.map((e) => (
        <View key={e.id} className='row' onClick={() => open(e.id)}>
          <Text>扩展：{e.name}</Text>
          <Text className='muted'>›</Text>
        </View>
      ))}
      {title.relations.map((r) => (
        <View key={r.id} className='muted'>
          <Text>
            {r.from_code} {RELATION[r.kind]} {r.to_code}
          </Text>
        </View>
      ))}
    </View>
  )
}

const RELATION: Record<TitleDetail['relations'][number]['kind'], string> = {
  REQUIRES: '需要',
  COMPATIBLE_WITH: '兼容',
  LANGUAGE_VARIANT_OF: '是另一语言版本：'
}

export function GameAvailability({ title }: Props) {
  return (
    <View className='card'>
      <View className='row'>
        <Text>在店</Text>
        <Text className={title.available_count > 0 ? '' : 'muted'}>
          {title.available_count > 0 ? `${title.available_count} 盒可用` : '暂无可用'}
        </Text>
      </View>
      {title.editions.length > 0 && (
        <View className='muted'>
          <Text>版本：{title.editions.map((e) => `${e.name}（${e.language}）`).join('、')}</Text>
        </View>
      )}
    </View>
  )
}
