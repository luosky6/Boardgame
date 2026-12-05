import { createApiClient } from '@boardgame/api-client'

/** 后台只通过生成的客户端访问后端（硬性规则 8）。同源，由 Nginx / Vite 代理到后端。 */
export const api = createApiClient({ baseUrl: window.location.origin })
