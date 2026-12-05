import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 后台由 Nginx 挂在 /admin/ 下（infra/nginx），开发时也用同一路径，并把后端请求代理到 8000 端口
export default defineConfig({
  base: '/admin/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
      '/health': 'http://localhost:8000'
    }
  }
})
