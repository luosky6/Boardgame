import { Image, Text, View } from '@tarojs/components'
import { clipboard, nav, toast } from '@/adapters'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { span, type TitleDetail } from '@/services/games'
import './index.scss'

/**
 * C-03 桌游详情的区块（IA §4 的顺序；S14c 定稿）。每个区块是独立组件，后续切片按需插入。
 * 顾客端只显示数量，不显示作品、版本、实体编号（S14c）。
 */
interface Props {
  title: TitleDetail
}

/** 只有一个版本时并入标题（"璀璨宝石 · 中文版"）；多个版本仍在在店状态里列出 */
const oneEdition = (t: TitleDetail) => (t.editions.length === 1 ? t.editions[0] : undefined)

/** 头图：封面模糊铺底 + 清晰封面 + 名称、别名、店员标签 */
export function GameHero({ title }: Props) {
  const { t } = useT()
  // 定稿 C-03：模糊封面铺底 + 右上封面 + 底部渐变；左下大标题与半透明标签
  const tags = [...title.staff_tags, ...(title.kind === 'EXPANSION' ? [t('扩展')] : [])]
  return (
    <View className='game-hero'>
      {title.cover_url && <Image className='game-hero__bg' src={title.cover_url} mode='aspectFill' />}
      {title.cover_url ? (
        <Image className='game-hero__cover' src={title.cover_url} mode='aspectFill' lazyLoad />
      ) : (
        <View className='game-hero__cover game-hero__cover--empty'>{title.name.slice(0, 1)}</View>
      )}
      <View className='game-hero__shade' />
      <View className='game-hero__text'>
        <Text className='game-hero__name'>{oneEdition(title) ? `${title.name} · ${oneEdition(title)!.name}` : title.name}</Text>
        {title.aliases.length > 0 && <Text className='game-hero__sub'>{title.aliases.join(' / ')}</Text>}
        {tags.length > 0 && (
          <View className='game-hero__tags'>
            {tags.map((tag) => (
              <Text key={tag} className='game-hero__tag'>
                {tag}
              </Text>
            ))}
          </View>
        )}
      </View>
    </View>
  )
}

/** 三格数据（定稿：三张小卡，标签在上、数值在下；难度用 ●○） */
export function GameStats({ title }: Props) {
  const { t } = useT()
  const playersText = title.skip_players.length
    ? t('{{n}} 人', { n: span(title) })
    : title.min_players === title.max_players
      ? t('{{count}} 人', { count: title.min_players })
      : t('{{min}}–{{max}} 人', { min: title.min_players, max: title.max_players, count: title.max_players })
  const dots = '●'.repeat(title.difficulty) + '○'.repeat(5 - title.difficulty)
  return (
    <View className='game-block'>
      <View className='game-stats'>
        <View className='game-stats__cell'>
          <Text className='game-stats__label'>{title.best_players.length ? t('人数（最佳 {{list}}）', { list: title.best_players.join(t('、')) }) : t('人数')}</Text>
          <Text className='game-stats__value'>{playersText}</Text>
        </View>
        <View className='game-stats__cell'>
          <Text className='game-stats__label'>{t('时长')}</Text>
          <Text className='game-stats__value'>{t('约 {{n}} 分钟', { n: title.duration_min })}</Text>
        </View>
        <View className='game-stats__cell'>
          <Text className='game-stats__label'>{t('难度')}</Text>
          <Text className='game-stats__value game-stats__dots'>{dots}</Text>
        </View>
      </View>
      {title.mechanics.length > 0 && (
        <View className='chips game-stats__mech'>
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

/** 在店状态（定稿：两行圆点列表 + 右上"可用 N / 共 M 盒"；只给数量，不给编号） */
export function GameStock({ title }: Props) {
  const { t } = useT()
  const total = title.available_count + title.on_table_count
  return (
    <View className='card game-card'>
      <View className='game-card__head'>
        <Text className='game-card__title'>{t('在店状态')}</Text>
        <Text className={`game-pill ${title.available_count > 0 ? 'game-pill--ok' : ''}`}>
          {title.available_count > 0 ? t('可用 {{n}} / 共 {{total}} 盒', { n: title.available_count, total }) : t('暂无可用')}
        </Text>
      </View>
      <View className='game-stock__row'>
        <Text>
          <Text className='game-stock__dot game-stock__dot--shelf'>●</Text> {t('在架')} <Text className='game-stock__num'>{title.available_count}</Text> {t('盒')}
        </Text>
        <Text className='game-stock__note'>{title.available_count > 0 ? t('可以找店员拿') : t('暂时没有在架')}</Text>
      </View>
      <View className='game-stock__row'>
        <Text>
          <Text className='game-stock__dot game-stock__dot--table'>●</Text> {t('在桌')} <Text className='game-stock__num'>{title.on_table_count}</Text> {t('盒')}
        </Text>
        <Text className='game-stock__note'>{title.on_table_count > 0 ? t('正在被玩') : '—'}</Text>
      </View>
      {title.editions.length > 1 && <View className='game-stock__note game-stock__ed'>{t('版本：{{list}}', { list: title.editions.map((e) => t('{{title}}（{{n}}）', { title: e.name, n: e.language })).join(t('、')) })}</View>}
    </View>
  )
}

export function GameRules({ title }: Props) {
  const { t } = useT()
  if (!title.rules_summary && title.tutorial_links.length === 0) return null
  return (
    <View className='card'>
      <Text className='card__title'>{t('规则简介')}</Text>
      {title.rules_summary && (
        <View className='game-rules'>
          <Text>{title.rules_summary}</Text>
        </View>
      )}
      {title.tutorial_links.map((l) => (
        // 小程序不能直接打开外部网页，统一复制链接
        <View key={l.url} className='row' onClick={() => clipboard.set(l.url).then(() => toast(t('链接已复制')))}>
          <Text>{t('教学：{{title}}', { title: l.title })}</Text>
          <Text className='muted'>{t('复制链接')}</Text>
        </View>
      ))}
    </View>
  )
}

/** 扩展与基础作品（版本之间的兼容关系只在店员端显示） */
export function GameExpansions({ title }: Props) {
  const { t } = useT()
  const open = (id: string) => nav.to(`${ROUTES.customer.C03Game}?id=${id}`)
  if (!title.base && title.expansions.length === 0) return null
  return (
    <View className='card'>
      {title.base && (
        <View className='row game-link' onClick={() => open(title.base!.id)}>
          <View className='game-link__body'>
            <Text className='game-link__title'>{t('基础作品 · {{name}}', { name: title.base.name })}</Text>
          </View>
          <Text className='muted'>›</Text>
        </View>
      )}
      {title.expansions.map((e) => (
        <View key={e.id} className='row game-link' onClick={() => open(e.id)}>
          <View className='game-link__body'>
            <Text className='game-link__title'>{t('扩展 · {{name}}', { name: e.name })}</Text>
          </View>
          <Text className='muted'>›</Text>
        </View>
      ))}
    </View>
  )
}
