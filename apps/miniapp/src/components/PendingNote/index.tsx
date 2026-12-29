import { Button, Text, View } from '@tarojs/components'
import { useT } from '@/i18n'
import { sinceText } from '@/services/timer'

interface Props {
  /** 这次操作的内容，例如"现金 ¥100" */
  text: string
  /** 提交时间（本机毫秒） */
  at: number
  busy: boolean
  onRetry: () => void
  onDrop: () => void
}

/** 上一次提交没收到结果（S37 spec §3）：处理完之前不能提交新的 */
export default function PendingNote({ text, at, busy, onRetry, onDrop }: Props) {
  const { t } = useT()
  return (
    <View className='card'>
      <View className='note note--warn'>
        <Text>{t('{{time}} 提交的“{{text}}”没有收到结果，可能已经登记。点“确认结果”：已经登记过的不会重复，没有登记过的会现在登记。', { time: sinceText(at, Date.now()), text })}</Text>
      </View>
      <View className='actions'>
        <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={onRetry}>
          {t('确认结果')}
        </Button>
        <Button disabled={busy || undefined} onClick={onDrop}>
          {t('不再登记')}
        </Button>
      </View>
    </View>
  )
}
