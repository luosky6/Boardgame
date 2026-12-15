import { useDidShow, useRouter } from '@tarojs/taro'
import { useEffect } from 'react'
import { nav, track, type TrackEntry, type TrackProps } from '@/adapters'
import { t, useLang } from '@/i18n'
import { PAGE_TITLES } from '@/i18n/pageTitles'

/**
 * 页面显示时发 page_view（DAT-02，tracking.md §3）。pageId 用界面编号（C-05、S-08 等）。
 * 属性只放业务 ID，不放个人资料。
 * 同时按当前语言改写导航栏标题（S22：构建期标题只能是中文），切换语言后立即改写。
 */
export function usePageView(pageId: string, props?: TrackProps, entry?: TrackEntry) {
  const { path } = useRouter()
  const lang = useLang()
  const title = PAGE_TITLES[path.split('?')[0]]
  useDidShow(() => {
    track.track('page_view', props, { page_id: pageId, entry: entry ?? 'direct' })
    if (title) nav.setTitle(t(title))
  })
  useEffect(() => {
    if (title) nav.setTitle(t(title))
  }, [lang, title])
}
