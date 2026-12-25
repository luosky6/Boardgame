import { Text, View } from '@tarojs/components'
import { lessonBlocks, type LessonLine } from '@boardgame/labels'
import Icon from '../Icon'
import Scene from './Scene'
import { rich, type Art } from './rich'
import './index.scss'

const words = (x: LessonLine, art: Art) => (
  <Text className='lt__line' userSelect>
    {x.name && <Text className='lt__name'>{rich(x.name, art)}　</Text>}
    {rich(x.text, art)}
  </Text>
)

const NONE: Art = {}

/** 讲解正文：按行写的文字显示成步骤、要点、提醒、表格和格子图（S31） */
export default function LessonText({ text, art = NONE }: { text: string; art?: Art }) {
  return (
    <View className='lt'>
      {lessonBlocks(text).map((b, i) => {
        if (b.type === 'scene') return <Scene key={i} frames={b.frames} art={art} />
        if (b.type === 'steps')
          return (
            <View key={i} className='lt__list'>
              {b.items.map((x, n) => (
                <View key={n} className='lt__item'>
                  <Text className='lt__num'>{b.start + n}</Text>
                  {words(x, art)}
                </View>
              ))}
            </View>
          )
        if (b.type === 'points')
          return (
            <View key={i} className='lt__list'>
              {b.items.map((x, n) => (
                <View key={n} className='lt__item'>
                  <View className='lt__dot' />
                  {words(x, art)}
                </View>
              ))}
            </View>
          )
        if (b.type === 'note')
          return (
            <View key={i} className='lt__note'>
              <Icon name='bell' size={32} className='lt__bell' />
              {words(b, art)}
            </View>
          )
        if (b.type === 'table')
          return (
            <View key={i} className='lt__table'>
              {b.rows.map((r, n) => (
                <View key={n} className={`lt__row ${n ? '' : 'lt__row--head'}`}>
                  {r.map((c, k) => (
                    <Text key={k} className='lt__td'>
                      {rich(c, art)}
                    </Text>
                  ))}
                </View>
              ))}
            </View>
          )
        if (b.type === 'grid')
          return (
            <View key={i} className='lt__grid'>
              {b.rows.map((r, n) => (
                <View key={n} className='lt__cells'>
                  {r.map((c, k) => (
                    <Text key={k} className={`lt__cell lt__cell--${c.tone}`}>
                      {c.text}
                    </Text>
                  ))}
                </View>
              ))}
            </View>
          )
        return (
          <Text key={i} className='lt__line' userSelect>
            {rich(b.text, art)}
          </Text>
        )
      })}
    </View>
  )
}
