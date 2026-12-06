import { useEffect } from 'react'
import { track, type TrackEntry } from '@/adapters'

/** 标签链接打开时的入口：NFC 标签的链接带 via=nfc，其余（二维码、订单码）记 qr。 */
export function scanEntry(via: string | undefined): TrackEntry {
  return via === 'nfc' ? 'nfc' : 'qr'
}

/**
 * 通过标签链接（/t、/g、/p）打开页面时发 scan_open（tracking.md §3）。
 * active 为 false（从列表进入）时不发。
 */
export function useScanOpen(pageId: string, target: 'table' | 'game' | 'pay', active: boolean, entry: TrackEntry = 'qr') {
  useEffect(() => {
    if (active) track.track('scan_open', { target }, { page_id: pageId, entry })
  }, [pageId, target, active, entry])
}
