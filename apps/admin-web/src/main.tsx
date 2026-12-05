// 先加载 TDesign 默认样式，再用设计令牌覆盖主题变量
import 'tdesign-react/es/style/index.css'
import '@boardgame/design-tokens/app.css'
import '@boardgame/design-tokens/tdesign.css'

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router'
import { Layout } from './Layout'
import { MENU } from './menu'
import { Placeholder } from './pages/Placeholder'

const router = createBrowserRouter(
  [
    {
      path: '/',
      element: <Layout />,
      children: [
        { index: true, element: <Navigate to='/overview' replace /> },
        ...MENU.map((item) => ({ path: item.path, element: <Placeholder item={item} /> })),
        { path: '*', element: <Navigate to='/overview' replace /> }
      ]
    }
  ],
  { basename: '/admin' }
)

const queryClient = new QueryClient()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>
)
