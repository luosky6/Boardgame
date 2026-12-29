import { useEffect, useState } from 'react'
import { Navigate, NavLink, Outlet, useLocation } from 'react-router'
import { useAccent } from './accent'
import { BusinessDayProvider } from './businessDay'
import './layout.css'
import { Button, Dropdown, Loading, Space, Typography } from 'tdesign-react'
import { CrumbContext } from './crumb'
import { LangSwitch, tt, useT } from './i18n'
import { HealthTag } from './HealthTag'
import { NavIcon } from './NavIcon'
import { LoadErrors } from './components/LoadErrors'
import { Brand } from './components/StoreLogo'
import { errorText } from './api'
import { menuTitle, useLogout, useMenus, useSession } from './session'
import { trackPage } from './track'

/**
 * 后台外框（定稿 FinalAdmin）：左侧 216 宽深色侧栏（图标 + 名称），右侧 60 高白色顶栏（左面包屑「首页 / 当前页」，
 * 右边服务状态、头像和角色名，点头像退出），内容区 20/24 内边距。菜单由后端按权限点给出（S28b）；未登录跳到扫码登录页。
 */
export function Layout() {
  const { pathname } = useLocation()
  const { t } = useT()
  useAccent()
  const [sub, setSub] = useState<string | undefined>()
  const { token, session, loading, error } = useSession()
  const menus = useMenus()
  const logout = useLogout()
  const active = pathname.split('/')[1]
  const all = menus.data ?? []
  // 隐藏的菜单不在导航里，直接打开网址仍能进（spec §4.2）；没有权限的不在返回结果里，跳到第一个能看的
  const current = all.find((m) => m.placement === 'SIDEBAR' && m.path === active)
  const code = current?.code
  useEffect(() => {
    if (code) trackPage(code)
  }, [code, pathname])
  if (!token || error) return <Navigate to='/login' replace />
  if (loading || !session || (menus.isPending && session.staff)) return <Loading fullscreen />

  const items = all.filter((m) => m.placement === 'SIDEBAR' && m.visible)
  const links = all.filter((m) => m.placement === 'TOPBAR' && m.visible)
  if (menus.data && !current && items.length) return <Navigate to={`/${items[0].path}`} replace />
  const role = session.staff?.role_name ? tt(session.staff.role_name) : t('员工')
  const who = session.staff?.display_name ? tt(session.staff.display_name) : undefined
  return (
    <div className='app'>
      <aside className='app-aside'>
        <Brand />
        <nav className='app-nav'>
          {items.map((m) => (
            <NavLink key={m.path} to={`/${m.path}`} className={`app-nav__item${m.path === active ? ' is-active' : ''}`}>
              <span className='app-nav__icon'>
                <NavIcon name={m.icon} />
              </span>
              {menuTitle(m)}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className='app-main'>
        <header className='app-header'>
          <div className='app-crumb'>
            {!current ? null : sub ? (
              <>
                <span>{menuTitle(current)}</span>
                <span>/</span>
                <span className='app-crumb__cur'>{sub}</span>
              </>
            ) : (
              <>
                <span>{t('首页')}</span>
                <span>/</span>
                <span className='app-crumb__cur'>{menuTitle(current)}</span>
              </>
            )}
          </div>
          <div className='app-header__right'>
            {links.map((m) => (
              <a key={m.code} className='app-bench' href={`/admin/${m.path}`} target={m.open_new ? '_blank' : undefined} rel='noreferrer'>
                {menuTitle(m)}
              </a>
            ))}
            <HealthTag />
            <LangSwitch />
            <Dropdown options={[{ content: t('退出登录'), value: 'logout' }]} onClick={logout} trigger='click'>
              <span className='app-user' role='button'>
                <span className='app-user__avatar'>{(who ?? role).slice(0, 1)}</span>
                {who}
                <span className='app-user__role'>{role}</span>
              </span>
            </Dropdown>
          </div>
        </header>
        <main className='app-content'>
          {current ? (
            <CrumbContext.Provider value={setSub}>
              <BusinessDayProvider>
                <LoadErrors />
                <Outlet />
              </BusinessDayProvider>
            </CrumbContext.Provider>
          ) : (
            <Space direction='vertical'>
              <Typography.Text>
                {menus.error ? t('菜单加载失败：{{reason}}', { reason: errorText(menus.error) }) : t('没有可以打开的菜单，请联系店长。')}
              </Typography.Text>
              <Button loading={menus.isFetching} onClick={() => menus.refetch()}>
                {t('重试')}
              </Button>
            </Space>
          )}
        </main>
      </div>
    </div>
  )
}
