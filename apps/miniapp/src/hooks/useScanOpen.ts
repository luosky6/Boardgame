import { useEffect } from 'react'
import { track } from '@/adapters'

/**
 * 通过标签链接（/t、/g、/p，扫码和碰 NFC 是同一个链接，无法区分）打开页面时发 scan_open（tracking.md §3）。
 * active 为 false（从列表进入）时不发。
 */
export function useScanOpen(pageId: string, target: 'table' | 'game' | 'pay', active: boolean) {
  useEffect(() => {
    if (active) track.track('scan_open', { target }, { page_id: pageId, entry: 'qr' })
  }, [pageId, target, active])
}
