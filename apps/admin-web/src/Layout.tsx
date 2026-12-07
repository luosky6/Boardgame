import { useEffect } from 'react'
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router'
import './layout.css'
import { Button, Layout as TLayout, Loading, Menu, Space } from 'tdesign-react'
import { HealthTag } from './HealthTag'
import { MENU } from './menu'
import { useLogout, useSession } from './session'
import { trackPage } from './track'

const { Header, Aside, Content } = TLayout

/** 左侧菜单（按权限点过滤）+ 顶部栏。未登录跳到扫码登录页。 */
export function Layout() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  useEffect(() => {
    const item = MENU.find((m) => m.path === pathname.split('/')[1])
    if (item) trackPage(item.id)
  }, [pathname])
  const { token, session, loading, error, can } = useSession()
  const logout = useLogout()
  if (!token || error) return <Navigate to='/login' replace />
  if (loading || !session) return <Loading fullscreen />

  const items = MENU.filter((m) => can(m.perm))
  const active = pathname.split('/')[1]
  if (!active || !items.some((m) => m.path === active)) {
    return items.length ? <Navigate to={`/${items[0].path}`} replace /> : <Navigate to='/login' replace />
  }
  return (
    <TLayout style={{ minHeight: '100vh' }}>
      <Aside className='app-aside'>
        <Menu
          theme='dark'
          className='app-menu'
          value={active}
          onChange={(v) => navigate(`/${v}`)}
          logo={
            <strong className='app-menu__logo'>
              <span className='app-menu__mark'>桌</span>
              桌游店后台
            </strong>
          }
        >
          {items.map((m) => (
            <Menu.MenuItem key={m.path} value={m.path}>
              {m.title}
            </Menu.MenuItem>
          ))}
        </Menu>
      </Aside>
      <TLayout>
        <Header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0 24px' }}>
          <span>门店：S001</span>
          <Space align='center'>
            <HealthTag />
            <span>
              {session.staff?.display_name}（{session.staff?.role_name}）
            </span>
            <Button variant='text' onClick={logout}>
              退出
            </Button>
          </Space>
        </Header>
        <Content style={{ padding: 24 }}>
          <Outlet />
        </Content>
      </TLayout>
    </TLayout>
  )
}
