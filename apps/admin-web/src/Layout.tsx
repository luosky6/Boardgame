import { Outlet, useLocation, useNavigate } from 'react-router'
import { Layout as TLayout, Menu } from 'tdesign-react'
import { HealthTag } from './HealthTag'
import { MENU } from './menu'

const { Header, Aside, Content } = TLayout

/** 左侧菜单 + 顶部栏（门店、当前用户、消息中心；S1 为占位） */
export function Layout() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const active = pathname.split('/')[1] || 'overview'
  return (
    <TLayout style={{ minHeight: '100vh' }}>
      <Aside>
        <Menu value={active} onChange={(v) => navigate(`/${v}`)} logo={<strong style={{ paddingLeft: 16 }}>桌游店后台</strong>}>
          {MENU.map((m) => (
            <Menu.MenuItem key={m.path} value={m.path}>
              {m.title}
            </Menu.MenuItem>
          ))}
        </Menu>
      </Aside>
      <TLayout>
        <Header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0 24px' }}>
          <span>门店：S001（占位）</span>
          <span style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
            <HealthTag />
            <span>消息中心（占位）</span>
            <span>未登录（S2 接入）</span>
          </span>
        </Header>
        <Content style={{ padding: 24 }}>
          <Outlet />
        </Content>
      </TLayout>
    </TLayout>
  )
}
