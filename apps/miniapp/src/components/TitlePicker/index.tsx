import { Button, Input, Text, View } from '@tarojs/components'
import { useState } from 'react'
import { toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import { useT } from '@/i18n'
import { call, errorText } from '@/services/api'
import { query, type TitleBrief } from '@/services/games'

export interface PickedTitle {
  id: string
  name: string
}

interface Props {
  value?: PickedTitle
  onChange: (t: PickedTitle | undefined) => void
  placeholder?: string
}

/** 搜作品名选一款（S8b：快速登记"想玩的桌游没有"、教学记录）。选中后显示为可取消的标签。 */
export default function TitlePicker({ value, onChange, placeholder }: Props) {
  const { t } = useT()
  const [q, setQ] = useState('')
  const [found, setFound] = useState<TitleBrief[]>()

  const search = async () => {
    try {
      setFound(await call<TitleBrief[]>('/api/v1/gam/titles' + query({ q: q.trim() || undefined, limit: 8 })))
    } catch (e) {
      toast(errorText(e))
    }
  }

  if (value) {
    return (
      <View className='chips'>
        <Text className='chip chip--on' onClick={() => onChange(undefined)}>
          {value.name} ×
        </Text>
      </View>
    )
  }
  return (
    <View>
      <View className='row'>
        <Input className='field' style={{ flex: 1 }} placeholder={placeholder ?? t('搜作品名')} value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={search} />
        <Button size='mini' onClick={search}>
          {t('搜索')}
        </Button>
      </View>
      {found && (
        <View className='chips'>
          {found.length === 0 && <Text className='muted'>{t('没有找到')}</Text>}
          {found.map((it) => (
            <Text key={it.id} className='chip' onClick={() => (onChange({ id: it.id, name: it.name }), setFound(undefined))}>
              + {it.name}
            </Text>
          ))}
        </View>
      )}
    </View>
  )
}
