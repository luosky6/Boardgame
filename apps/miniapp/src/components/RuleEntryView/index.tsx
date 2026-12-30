import { Text, View } from '@tarojs/components'
import { dictLabel } from '@boardgame/labels'
import { N_, useT } from '@/i18n'
import { originalText, originText } from '@/services/ruleText'
import type { RuleEntry } from '@/services/rules'

type Note = RuleEntry['notes'][number]

// 给顾客看的说法和字典不同的才写在这里，其余用字典
const NOTES: Partial<Record<Note['kind'], string>> = {
  ERRATA: N_('官方勘误'),
  PITFALL: N_('易错提示'),
  UNCLEAR: N_('未明确之处')
}

/** 勘误、官方答疑、易错提示：种类、出处和内容 */
export function RuleNoteView({ note: n }: { note: Note }) {
  const { t } = useT()
  const own = NOTES[n.kind]
  return (
    <View className={`rules__note ${n.marked ? 'rules__note--on' : ''}`}>
      <Text className='rules__note-kind'>{`${own ? t(own) : dictLabel('rul.patch_kind', n.kind)} · ${n.basis}`}</Text>
      <Text userSelect>{n.text}</Text>
    </View>
  )
}

/** 一条规则书条目的原文：出处、语言、勘误在前。basisId 加在第一处依据上，用来滚动定位 */
export default function RuleEntryView({ entry: e, basisId }: { entry: RuleEntry; basisId?: string }) {
  const note = (n: Note) => <RuleNoteView key={n.basis + n.text} note={n} />
  const first = e.segments.findIndex((s) => s.marked)
  return (
    <View className='rules__entry'>
      <View className='rules__entry-head'>
        <Text className='rules__entry-from'>{[e.label, originText(e.origin)].filter(Boolean).join(' · ')}</Text>
        {e.original && <Text className='tag tag--gray'>{originalText(e.original)}</Text>}
      </View>
      {e.title && <Text className='rules__entry-title'>{e.title}</Text>}
      {e.notes.filter((n) => n.kind === 'ERRATA').map(note)}
      <Text className='rules__entry-text' userSelect>
        {e.segments.map((s, k) => (
          <Text key={k} id={k === first ? basisId : undefined} className={s.marked ? 'rules__mark' : ''}>
            {s.text}
          </Text>
        ))}
      </Text>
      {e.notes.filter((n) => n.kind !== 'ERRATA').map(note)}
    </View>
  )
}
