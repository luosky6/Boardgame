import { useEffect, useState } from 'react'
import { Navigate, NavLink, Outlet, useLocation } from 'react-router'
import './layout.css'
import { Dropdown, Loading } from 'tdesign-react'
import { CrumbContext } from './crumb'
import { HealthTag } from './HealthTag'
import { MENU } from './menu'
import { NavIcon } from './NavIcon'
import { BrandMark } from './components/StoreLogo'
import { useLogout, useSession } from './session'
import { trackPage } from './track'

/**
 * 后台外框（定稿 FinalAdmin）：左侧 216 宽深色侧栏（图标 + 名称），右侧 60 高白色顶栏（左面包屑「首页 / 当前页」，
 * 右边服务状态、头像和角色名，点头像退出），内容区 20/24 内边距。菜单按权限点过滤；未登录跳到扫码登录页。
 */
export function Layout() {
  const { pathname } = useLocation()
  const [sub, setSub] = useState<string | undefined>()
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
  const current = items.find((m) => m.path === active)
  if (!current) {
    return items.length ? <Navigate to={`/${items[0].path}`} replace /> : <Navigate to='/login' replace />
  }
  const role = session.staff?.role_name ?? '员工'
  return (
    <div className='app'>
      <aside className='app-aside'>
        <div className='app-brand'>
          <BrandMark />
          <div>
            <div className='app-brand__name'>桌游店</div>
            <div className='app-brand__sub'>{role}后台</div>
          </div>
        </div>
        <nav className='app-nav'>
          {items.map((m) => (
            <NavLink key={m.path} to={`/${m.path}`} className={`app-nav__item${m.path === active ? ' is-active' : ''}`}>
              <span className='app-nav__icon'>
                <NavIcon name={m.icon} />
              </span>
              {m.title}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className='app-main'>
        <header className='app-header'>
          <div className='app-crumb'>
            {sub ? (
              <>
                <span>{current.title}</span>
                <span>/</span>
                <span className='app-crumb__cur'>{sub}</span>
              </>
            ) : (
              <>
                <span>首页</span>
                <span>/</span>
                <span className='app-crumb__cur'>{current.title}</span>
              </>
            )}
          </div>
          <div className='app-header__right'>
            <HealthTag />
            <Dropdown options={[{ content: '退出登录', value: 'logout' }]} onClick={logout} trigger='click'>
              <span className='app-user' role='button'>
                <span className='app-user__avatar'>{(session.staff?.display_name ?? role).slice(0, 1)}</span>
                {session.staff?.display_name}
                <span className='app-user__role'>{role}</span>
              </span>
            </Dropdown>
          </div>
        </header>
        <main className='app-content'>
          <CrumbContext.Provider value={setSub}>
            <Outlet />
          </CrumbContext.Provider>
        </main>
      </div>
    </div>
  )
}
