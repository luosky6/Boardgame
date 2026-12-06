import type { PropsWithChildren } from 'react'
import { storage, track } from '@/adapters'
import { TOKEN_KEY } from '@/services/api'

import '@boardgame/design-tokens/app.css'
import '@boardgame/design-tokens/nutui.css'
import './app.scss'

// 埋点带上当前登录令牌（服务端据此记 user_id）
track.configure({ token: () => storage.get<string>(TOKEN_KEY) })

function App({ children }: PropsWithChildren) {
  return children
}

export default App
