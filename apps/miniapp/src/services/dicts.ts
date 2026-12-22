import { configureDicts, dictColor, type DictType } from '@boardgame/labels'
import { storage } from '@/adapters'
import { call } from './api'

/**
 * 数据字典在小程序的接入（S28c）：启动时先用本机缓存，再取最新的；语义色 → 状态标签的样式。
 * 页面取名称用 @boardgame/labels 的 dictLabel / dictOptions；组件里要用 useT()，字典变化时才会重渲染。
 */
const KEY = 'app.dicts'

export const startDicts = () =>
  configureDicts({
    fetch: () => call('/api/v1/plt/dicts', { public: true }),
    read: () => storage.get(KEY),
    write: (data) => storage.set(KEY, data)
  })

const TAG = ['tag--gray', 'tag--brand', 'tag--success', 'tag--warning', 'tag--danger', 'tag--violet']
const COLORS = ['gray', 'brand', 'green', 'orange', 'red', 'violet']

/** 状态标签的类名，例如 "tag tag--success" */
export const dictTag = (type: DictType, value: string) => `tag ${TAG[COLORS.indexOf(dictColor(type, value))]}`
