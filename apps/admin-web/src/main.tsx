// React 19 下 TDesign 的 MessagePlugin / DialogPlugin 需要这个适配器，否则命令式弹出时报错
import 'tdesign-react/es/_util/react-19-adapter'
// 先加载 TDesign 默认样式，再用设计令牌覆盖主题变量
import 'tdesign-react/es/style/index.css'
import '@boardgame/design-tokens/app.css'
import '@boardgame/design-tokens/tdesign.css'
import './dialog.css'
// 定稿字体 Noto Sans SC 随站点自带（按字符区间切片，页面用到哪段字才下载哪段），不依赖用户电脑装没装
import '@fontsource/noto-sans-sc/400.css'
import '@fontsource/noto-sans-sc/500.css'
import '@fontsource/noto-sans-sc/600.css'
import '@fontsource/noto-sans-sc/700.css'

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, StrictMode, Suspense, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import { Loading } from 'tdesign-react'
import { LangProvider } from './i18n'
import { ApiError } from './api'
import { restoreAccent } from './accent'
import { startDicts } from './dicts'
import { Layout } from './Layout'
import { MENU_PATHS, type MenuCode } from './menu'
import { Login } from './pages/Login'
import { Placeholder } from './pages/Placeholder'

// 登录前不加载各业务页，进入对应路由时再取模块。
const Workbench = lazy(() => import('./pages/agent/Workbench').then((m) => ({ default: m.Workbench })))
const Audit = lazy(() => import('./pages/Audit').then((m) => ({ default: m.Audit })))
const DevicesPage = lazy(() => import('./pages/devices').then((m) => ({ default: m.DevicesPage })))
const FinancePage = lazy(() => import('./pages/finance').then((m) => ({ default: m.FinancePage })))
const GamesPage = lazy(() => import('./pages/games').then((m) => ({ default: m.GamesPage })))
const AnalyticsPage = lazy(() => import('./pages/analytics').then((m) => ({ default: m.AnalyticsPage })))
const MembersPage = lazy(() => import('./pages/members').then((m) => ({ default: m.MembersPage })))
const TemplatesPage = lazy(() => import('./pages/ops/Templates').then((m) => ({ default: m.TemplatesPage })))
const OverviewPage = lazy(() => import('./pages/overview').then((m) => ({ default: m.OverviewPage })))
const QualityPage = lazy(() => import('./pages/quality').then((m) => ({ default: m.QualityPage })))
const RulesPage = lazy(() => import('./pages/rules').then((m) => ({ default: m.RulesPage })))
const StaffPage = lazy(() => import('./pages/Staff').then((m) => ({ default: m.StaffPage })))
const StorePage = lazy(() => import('./pages/Store').then((m) => ({ default: m.StorePage })))
const SystemPage = lazy(() => import('./pages/system').then((m) => ({ default: m.SystemPage })))

restoreAccent()
void startDicts()

/** 菜单编号 → 页面；少登记一个编译不过。工作台是整页，不套后台框架，单独登记路由 */
const PAGES: Record<Exclude<MenuCode, 'WORKBENCH'>, ReactNode> = {
  'M-04': <StorePage />,
  'M-05': <GamesPage />,
  'M-09': <StaffPage />,
  'M-06': <RulesPage />,
  'M-08': <FinancePage />,
  'M-07': <MembersPage />,
  'M-12': <Audit />,
  'M-10': <TemplatesPage />,
  'M-02': <AnalyticsPage />,
  'M-01': <OverviewPage />,
  'M-11': <QualityPage />,
  'M-13': <SystemPage />,
  'M-14': <DevicesPage />,
  'M-03': <Placeholder code='M-03' />
}

const router = createBrowserRouter(
  [
    { path: '/login', element: <Login /> },
    // S27d 店长工作台：整页，不套后台框架
    { path: `/${MENU_PATHS.WORKBENCH}`, element: <Suspense fallback={<Loading />}><Workbench /></Suspense> },
    {
      path: '/',
      element: <Layout />,
      children: [
        ...Object.entries(PAGES).map(([code, element]) => ({
          path: MENU_PATHS[code as MenuCode],
          element: <Suspense key={code} fallback={<Loading />}>{element}</Suspense>
        })),
        { path: '*', element: null }
      ]
    }
  ],
  { basename: '/admin' }
)

const queryClient = new QueryClient({ defaultOptions: { queries: {
      refetchOnWindowFocus: false,
      // 断网时也照常请求并报错，不然页面会一直停在旧数据上又不提示（S47）
      networkMode: 'always',
      // 4xx 再试也一样，直接显示；其余再试两次
      retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status < 500)
    } } })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <LangProvider>
        <RouterProvider router={router} />
      </LangProvider>
    </QueryClientProvider>
  </StrictMode>
)
