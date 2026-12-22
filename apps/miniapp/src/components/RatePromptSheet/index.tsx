import { Image, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { storage, toast, track } from '@/adapters'
import Icon from '@/components/Icon'
import RateStars from '@/components/RateStars'
import Sheet from '@/components/Sheet'
import { errorText } from '@/services/api'
import { useT } from '@/i18n'
import { library, type RatePrompt } from '@/services/games'
import './index.scss'

const KEY = 'gam.ratePrompted' // 已经弹过的桌位会话（同一会话只弹一次）
const KEEP = 20

/**
 * 结账后打分（S16 spec §4）：付清后查本人最近一次（时限在后台设置，默认 12 小时）结束的桌位会话里玩过、还没打分的作品，
 * 有就从底部弹出；"下次再说"或提交后记下这个桌位会话，不再弹。
 */
export default function RatePromptSheet({ when }: { when: boolean }) {
  const { t } = useT()
  const [prompt, setPrompt] = useState<RatePrompt>()
  const [stars, setStars] = useState<Record<string, number>>({})
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!when) return
    library
      .ratePrompt()
      .then((p) => {
        const done = storage.get<string[]>(KEY) ?? []
        if (p.table_session_id && p.titles.length && !done.includes(p.table_session_id)) setPrompt(p)
      })
      .catch(() => undefined)
  }, [when])

  const close = () => {
    if (prompt?.table_session_id) {
      const done = storage.get<string[]>(KEY) ?? []
      storage.set(KEY, [...done.filter((x) => x !== prompt.table_session_id), prompt.table_session_id].slice(-KEEP))
    }
    setPrompt(undefined)
  }
  const submit = async () => {
    const picked = Object.entries(stars).filter(([, n]) => n > 0)
    if (!picked.length) return toast(t('点星星打分'))
    setBusy(true)
    try {
      for (const [id, n] of picked) {
        await library.rate(id, n)
        track.track('title_rate', { title_id: id, stars: n })
      }
      toast(t('谢谢你的评分'))
      close()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet dim open={!!prompt} onClose={close}>
      {prompt && (
        <View className='rate-prompt'>
          <View className='rate-prompt__head'>
            <Text className='rate-prompt__title'>{t('今天玩得怎么样？')}</Text>
            <View className='rate-prompt__close' onClick={close}>
              <Icon name='close' size={36} />
            </View>
          </View>
          <Text className='muted'>{t('给本次在桌上玩过的桌游打个分，帮其他顾客挑游戏')}</Text>
          {prompt.titles.map((it) => (
            <View key={it.id} className='rate-prompt__row'>
              {it.cover_url ? (
                <Image className='rate-prompt__cover' src={it.cover_url} mode='aspectFill' />
              ) : (
                <View className='rate-prompt__cover rate-prompt__cover--empty'>{it.name.slice(0, 1)}</View>
              )}
              <View className='rate-prompt__body'>
                <Text className='rate-prompt__name'>{it.name}</Text>
                <RateStars size='md' value={stars[it.id] ?? 0} onChange={(n) => setStars({ ...stars, [it.id]: n })} />
              </View>
            </View>
          ))}
          <View className='rate-prompt__actions'>
            <View className='btn btn--ghost rate-prompt__btn rate-prompt__btn--later' onClick={close}>
              {t('下次再说')}
            </View>
            <View className={`btn btn--primary rate-prompt__btn ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && submit()}>
              {t('提交')}
            </View>
          </View>
        </View>
      )}
    </Sheet>
  )
}
