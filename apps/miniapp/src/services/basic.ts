import { N_, t } from '@boardgame/i18n'
import type { components } from '@boardgame/api-client'
import { storage } from '@/adapters'
import { call, newIdempotencyKey } from '@/services/api'

type S = components['schemas']
export type BasicHome = S['BasicHome']
export type TitleRules = S['TitleRules']
export type BasicOut = S['BasicOut']
export type BasicGames = S['BasicGames']
export type BasicGame = S['BasicGame']
export type BasicPrices = S['BasicPrices']
export type BasicHours = S['BasicHours']
export type Topic = BasicHome['topics'][number]
export type Level = NonNullable<BasicGames['level']>
export interface BasicQuery {
  text?: string
  topic?: Topic
  players?: number
  minutes?: number
  level?: Level
  /** 选桌游时不限条件也列出 */
  browse?: boolean
  /** 换一批 */
  offset?: number
}

const API = '/api/v1/rul/basic'
const VISITOR_KEY = 'assistant.visitor'

/** 没登录时用来分开计算查询频率的本机编号，不含个人资料 */
function visitor(): string {
  let id = storage.get<string>(VISITOR_KEY)
  if (!id) storage.set(VISITOR_KEY, (id = newIdempotencyKey()))
  return id
}

/** 最近一次的首页信息：从首页进对话页时先用它画出来，不用等请求 */
let last: BasicHome | undefined
export const lastHome = () => last

/** 首页输入框的位置（真实像素，bottom 是底边离窗口底部多远）：对话页的输入框从这里滑到底部。用一次就清掉 */
export type AskBox = { bottom: number; left: number; width: number }
let lift: AskBox | undefined
export const askLift = {
  set: (box: AskBox) => {
    lift = box
  },
  take: () => {
    const box = lift
    lift = undefined
    return box
  }
}

/** 基础查询（S26，RUL-08）：不需要登录，识别、过滤和限频都在后端 */
export const basic = {
  home: async () => (last = await call<BasicHome>(API, { public: true })),
  /** 某款桌游有没有规则、能不能初次教学 */
  title: (id: string) => call<TitleRules>(`${API}/titles/${id}`),
  query: (q: BasicQuery) => call<BasicOut>(`${API}/query`, { method: 'POST', body: { ...q, visitor: visitor() }, idempotent: false, public: true })
}

export const TOPICS: Record<Topic, { icon: 'box' | 'map' | 'coin' | 'clock'; name: string; hint: string; ask: string }> = {
  GAMES: { icon: 'box', name: N_('选桌游'), hint: N_('按人数、时长和难度挑选'), ask: N_('帮我选桌游') },
  TABLES: { icon: 'map', name: N_('空桌'), hint: N_('查看当前空桌，或提前预约'), ask: N_('现在有空桌吗') },
  PRICES: { icon: 'coin', name: N_('价格'), hint: N_('桌费单价和封顶'), ask: N_('怎么收费') },
  HOURS: { icon: 'clock', name: N_('营业时间'), hint: N_('今天的开门和打烊时间'), ask: N_('营业到几点') }
}

/** 首页输入框下的气泡。在桌的人不需要看空桌，"选桌游"改成"换一款玩" */
export const shortcutsOf = (home: BasicHome): { topic: Topic; text: string }[] =>
  home.shortcuts
    .filter((x) => !(home.seated && x === 'TABLES'))
    .map((topic) => ({ topic, text: home.seated && topic === 'GAMES' ? N_('换一款玩') : TOPICS[topic].ask }))

export const minutesText = (n: number) =>
  n === 30 ? t('半小时左右') : n >= 60 && n % 30 === 0 ? t('{{count}} 小时左右', { count: n / 60 }) : t('{{n}} 分钟左右', { n })
