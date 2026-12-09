import { createHash } from 'node:crypto'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 开发时接口转发到哪里（ADR 0010）：默认本机后端；DEV_API_TARGET 设成 test 环境地址时，本机只跑前端、接口接到 test 环境。
// test 环境有站点密码：转发时按 DEV_API_SITE_USER / DEV_API_SITE_PASSWORD 带上站点 Cookie（算法同 infra/nginx/40-site-auth.sh）。
const API_TARGET = process.env.DEV_API_TARGET || 'http://localhost:8000'
const SITE_PASSWORD = process.env.DEV_API_SITE_PASSWORD
const SITE_COOKIE = SITE_PASSWORD
  ? `bg_site=${createHash('sha256')
      .update(`boardgame-site:${process.env.DEV_API_SITE_USER || 'boardgame'}:${SITE_PASSWORD}`)
      .digest('hex')}`
  : undefined
const apiProxy = { target: API_TARGET, changeOrigin: true, ...(SITE_COOKIE ? { headers: { Cookie: SITE_COOKIE } } : {}) }

// 后台由 Nginx 挂在 /admin/ 下（infra/nginx），开发时也用同一路径，并把后端请求代理到 API_TARGET
export default defineConfig({
  base: '/admin/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': apiProxy,
      '/health': apiProxy
    }
  }
})
