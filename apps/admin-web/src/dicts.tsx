import { configureDicts, dictColor, dictLabel, type DictColor, type DictType } from '@boardgame/labels'
import { Tag } from 'tdesign-react'
import { api, unwrap } from './api'
import { Pill, type Tone } from './components/Detail'

/**
 * 数据字典在后台的接入（S28c）：启动时先用本机缓存，再取最新的；语义色 → 胶囊和 TDesign 标签的颜色。
 * 页面取名称用 @boardgame/labels 的 dictLabel / dictOptions；组件里要用 useT()，字典变化时才会重渲染。
 */
const KEY = 'admin.dicts'

export const startDicts = () =>
  configureDicts({
    fetch: () => unwrap(api.GET('/api/v1/plt/dicts')),
    read: () => JSON.parse(localStorage.getItem(KEY) ?? 'null') as unknown,
    write: (data) => localStorage.setItem(KEY, JSON.stringify(data))
  })

export const TONE: Record<DictColor, Tone> = { gray: 'gray', brand: 'blue', green: 'green', orange: 'orange', red: 'red', violet: 'violet' }
const THEME = { gray: 'default', brand: 'primary', green: 'success', orange: 'warning', red: 'danger', violet: 'default' } as const
const VIOLET = '#5b3fb0' // TDesign 标签没有紫色主题，和胶囊用同一个色值

interface Props {
  type: DictType
  value: string
}

/** 详情页的状态胶囊 */
export const DictPill = ({ type, value }: Props) => <Pill tone={TONE[dictColor(type, value)]}>{dictLabel(type, value)}</Pill>

/** 列表里的状态标签 */
export function DictTag({ type, value }: Props) {
  const color = dictColor(type, value)
  return (
    <Tag theme={THEME[color]} color={color === 'violet' ? VIOLET : undefined}>
      {dictLabel(type, value)}
    </Tag>
  )
}

/** 工作台自己的标签样式（wb-tag）用的颜色类名 */
const WB: Record<DictColor, string> = { gray: 'gray', brand: 'brand', green: 'ok', orange: 'warn', red: 'bad', violet: 'violet' }
export const wbTone = (type: DictType, value: string) => WB[dictColor(type, value)]
