import { useDidShow, useRouter } from '@tarojs/taro'
import { useEffect } from 'react'
import { nav, track, type TrackEntry, type TrackProps } from '@/adapters'
import { t, useLang } from '@/i18n'
import { PAGE_TITLES } from '@/i18n/pageTitles'

/**
 * 页面显示时发 page_view（DAT-02，tracking.md §3）。pageId 用界面编号（C-05、S-08 等）。
 * 属性只放业务 ID，不放个人资料。
 * customTitle：标题由数据决定的页面传（例如店长自定义的助手名字），不传用 PAGE_TITLES。
 * 同时按当前语言改写导航栏标题（S22：构建期标题只能是中文），切换语言后立即改写。
 */
export function usePageView(pageId: string, props?: TrackProps, entry?: TrackEntry, customTitle?: string) {
  const { path } = useRouter()
  const lang = useLang()
  const fixed = PAGE_TITLES[path.split('?')[0]]
  const title = customTitle ?? (fixed && t(fixed))
  useDidShow(() => {
    track.track('page_view', props, { page_id: pageId, entry: entry ?? 'direct' })
    if (title) nav.setTitle(title)
  })
  useEffect(() => {
    if (title) nav.setTitle(title)
  }, [lang, title])
}
