import { useDidShow } from '@tarojs/taro'
import { track, type TrackEntry, type TrackProps } from '@/adapters'

/**
 * 页面显示时发 page_view（DAT-02，tracking.md §3）。pageId 用界面编号（C-05、S-08 等）。
 * 属性只放业务 ID，不放个人资料。
 */
export function usePageView(pageId: string, props?: TrackProps, entry?: TrackEntry) {
  useDidShow(() => {
    track.track('page_view', props, { page_id: pageId, entry: entry ?? 'direct' })
  })
}
