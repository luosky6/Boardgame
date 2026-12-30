import { Button, Image, Input, Text, Textarea, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { toast } from '@/adapters'
import { useT } from '@/i18n'
import Cover from '@/components/Cover'
import Sheet from '@/components/Sheet'
import TabBar from '@/components/TabBar'
import { usePageView } from '@/hooks/usePageView'
import { useSession } from '@/hooks/useSession'
import { MANAGER_TABS, ROUTES } from '@/routes'
import { span } from '@/services/games'
import { errorText } from '@/services/api'
import { manager, type TitleBrief, type TitleDraft } from '@/services/manager'
import './index.scss'

interface Form {
  name: string
  min: string
  max: string
  duration: string
  difficulty: string
}

const toForm = (d: TitleDraft): Form => ({
  name: d.name,
  min: String(d.min_players),
  max: String(d.max_players),
  duration: String(d.duration_min),
  difficulty: String(d.difficulty)
})

/**
 * M-02 桌游（S20，定稿方案 A2）：按名称或编号搜索作品；「新增作品」弹层粘贴集石链接 → 从集石填写（S19）→
 * 可改名称、人数、时长、难度 → 保存（原新增作品接口，带幂等键）。封面、简介、机制、推荐标签按集石草稿一起保存。
 */
export default function M02Games() {
  usePageView('M-02')
  const { t } = useT()
  useSession({ staff: true, manager: true })
  const [q, setQ] = useState('')
  const [titles, setTitles] = useState<TitleBrief[]>()
  const [open, setOpen] = useState(false)
  const [link, setLink] = useState('')
  const [draft, setDraft] = useState<TitleDraft>()
  const [form, setForm] = useState<Form>()
  const [busy, setBusy] = useState(false)

  const search = (text = q) =>
    manager
      .titles(text.trim())
      .then(setTitles)
      .catch((e) => toast(errorText(e)))
  useDidShow(() => {
    search()
  })

  const fill = async () => {
    setBusy(true)
    try {
      const d = await manager.draft(link)
      setDraft(d)
      setForm(toForm(d))
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const save = async () => {
    if (!draft || !form) return
    setBusy(true)
    try {
      const created = await manager.createTitle({
        kind: 'BASE',
        name: form.name.trim(),
        aliases: draft.aliases,
        min_players: Number(form.min),
        max_players: Number(form.max),
        // 店长改过人数范围时，去掉落在范围外的
        best_players: draft.best_players.filter((n) => n >= Number(form.min) && n <= Number(form.max)),
        skip_players: draft.skip_players.filter((n) => n > Number(form.min) && n < Number(form.max)),
        duration_min: Number(form.duration),
        difficulty: Number(form.difficulty),
        cover_url: draft.cover_url,
        rules_summary: draft.rules_summary,
        term_ids: draft.term_ids
      })
      toast(t('已新增 {{code}}', { code: created.code }))
      setOpen(false)
      setDraft(undefined)
      setForm(undefined)
      setLink('')
      search()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const field = (key: keyof Form, label: string) => (
    <View className='m02-field'>
      <Text className='m02-field__k'>{label}</Text>
      <Input className='m02-field__v' type={key === 'name' ? 'text' : 'number'} value={form?.[key]} onInput={(e) => form && setForm({ ...form, [key]: e.detail.value })} />
    </View>
  )

  return (
    <View className='page page--with-bar m02'>
      <Text className='page__title'>{t('桌游')}</Text>
      <View className='search'>
        <Input className='search__input' placeholder={t('按名称或编号搜索')} value={q} confirmType='search' onInput={(e) => setQ(e.detail.value)} onConfirm={() => search()} />
      </View>
      <View className='card'>
        {titles?.length === 0 && <Text className='muted'>{t('没有找到作品')}</Text>}
        {titles?.map((it) => (
          <View key={it.id} className='list__row'>
            <Cover name={it.name} url={it.cover_url} />
            <View className='list__main'>
              <Text className='list__title'>{it.name}</Text>
              <Text className='muted'>
                {it.code} · {t('{{n}} 人', { n: span(it, '~') })} ·{' '}
                {t('{{n}} 分钟', { n: it.duration_min })}
              </Text>
            </View>
            {it.in_store === false ? (
              <Text className='tag'>{t('只在资料库')}</Text>
            ) : (
              <Text className={`tag ${it.available_count ? 'tag--success' : 'tag--warning'}`}>{t('在架 {{n}}', { n: it.available_count })}</Text>
            )}
          </View>
        ))}
      </View>
      <View className='fab' onClick={() => setOpen(true)}>
        <Text>{t('＋ 新增作品')}</Text>
      </View>

      <Sheet open={open} onClose={() => setOpen(false)} dim>
        <View className='m02-sheet'>
          <Text className='sec__title'>{t('新增作品')}</Text>
          <View className='m02-link'>
            <Input className='m02-link__input' placeholder={t('粘贴集石作品页链接')} value={link} onInput={(e) => setLink(e.detail.value)} />
            <Button size='mini' loading={busy || undefined} disabled={!link.trim() || busy || undefined} onClick={fill}>
              {t('从集石填写')}
            </Button>
          </View>
          {!draft && <Text className='muted m02-hint'>{t('在集石搜到这款游戏，复制作品页链接粘贴到这里。需要细改的字段到电脑后台编辑。')}</Text>}
          {draft && form && (
            <>
              <View className='m02-draft'>
                {draft.cover_url ? <Image className='m02-draft__cover' src={draft.cover_url} mode='aspectFill' /> : <View className='m02-draft__cover' />}
                <View className='m02-draft__body'>
                  <Text className='muted'>{draft.aliases.join(t('，')) || t('无英文名')}</Text>
                  <Text className='muted'>
                    {draft.publisher ? `${t('出版社 {{name}}', { name: draft.publisher })} · ` : ''}
                    {t('分类、机制和标签 {{n}} 个', { n: draft.term_ids.length })}
                  </Text>
                  {draft.unmatched_modes.length > 0 && <Text className='muted'>{t('词表里没有：{{list}}', { list: draft.unmatched_modes.join(t('、')) })}</Text>}
                </View>
              </View>
              {field('name', t('名称'))}
              <View className='m02-row'>
                {field('min', t('人数下限'))}
                {field('max', t('人数上限'))}
              </View>
              <View className='m02-row'>
                {field('duration', t('时长（分钟）'))}
                {field('difficulty', t('难度 1~5'))}
              </View>
              {draft.rules_summary && <Textarea className='m02-summary' value={draft.rules_summary} disabled autoHeight maxlength={-1} />}
              <Button type='primary' loading={busy || undefined} disabled={busy || !form.name.trim() || undefined} onClick={save}>
                {t('核对无误，保存')}
              </Button>
            </>
          )}
        </View>
      </Sheet>
      <TabBar tabs={MANAGER_TABS} current={ROUTES.manager.M02Games} />
    </View>
  )
}
