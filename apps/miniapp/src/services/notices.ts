import type { components } from '@boardgame/api-client'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useEffect, useRef, useState } from 'react'
import { realtime, sound, storage } from '@/adapters'
import { call, TOKEN_KEY } from '@/services/api'

export type Notice = components['schemas']['NotificationOut']

const API = '/api/v1/plt'
const TABLET_KEY = 'staff.tablet'

export const notices = {
  list: () => call<Notice[]>(`${API}/notifications`),
  unread: () => call<{ count: number }>(`${API}/notifications/unread-count`),
  read: () => call<void>(`${API}/notifications/read`, { method: 'POST', idempotent: false })
}

/** 常驻平板模式：收到新工单 / 新异常时响提示音（只存本机） */
export const tablet = {
  on: () => !!storage.get<boolean>(TABLET_KEY),
  set: (v: boolean) => storage.set(TABLET_KEY, v)
}

// ---------- 全局一条实时连接，多个页面共享 ----------

type Listener = (kind: string) => void
const listeners = new Set<Listener>()
let stop: (() => void) | undefined

function emit(kind: string) {
  if (kind === 'notifications' && tablet.on()) sound.ding()
  listeners.forEach((l) => l(kind))
}

function ensureConnected() {
  if (stop) return
  const token = storage.get<string>(TOKEN_KEY)
  if (!token) return
  stop = realtime.connect(`${API}/stream`, { Authorization: `Bearer ${token}` }, emit)
}

/**
 * 页面显示时订阅实时信号（S8a spec §5）：kinds 里的信号、重连（connected）和小程序轮询（poll）都会触发 onChange。
 * 页面隐藏时退订；没有订阅者时断开连接。
 */
export function useRealtime(kinds: string[], onChange: () => void) {
  const cb = useRef(onChange)
  cb.current = onChange
  const mine = useRef<Listener>()
  useDidShow(() => {
    const l: Listener = (k) => {
      if (k === 'connected' || k === 'poll' || kinds.includes(k)) cb.current()
    }
    mine.current = l
    listeners.add(l)
    ensureConnected()
  })
  const leave = () => {
    if (mine.current) listeners.delete(mine.current)
    mine.current = undefined
    if (listeners.size === 0) {
      stop?.()
      stop = undefined
    }
  }
  useDidHide(leave)
  useEffect(() => leave, [])
}

/** 店员未读通知数（标签栏、S-09 角标） */
export function useUnread(enabled: boolean) {
  const [count, setCount] = useState(0)
  const load = () => {
    if (!enabled) return
    notices
      .unread()
      .then((r) => setCount(r.count))
      .catch(() => undefined)
  }
  useDidShow(load)
  useRealtime(['notifications'], load)
  return count
}
