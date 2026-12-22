import type { PropsWithChildren } from 'react'
// 多语言最先初始化：登记词典并恢复上次选择的语言（S22）
import '@/i18n'
import { adapterMode, layoutMode, storage, track } from '@/adapters'
import { TOKEN_KEY } from '@/services/api'
import { loadAccent } from '@/services/accent'
import { loadKeepDays } from '@/services/channel'
import { startDicts } from '@/services/dicts'

import '@boardgame/design-tokens/miniapp.css'
import '@boardgame/design-tokens/nutui.css'
import './app.scss'

// 埋点带上当前登录令牌（服务端据此记 user_id）
track.configure({ token: () => storage.get<string>(TOKEN_KEY) })

// 渠道码本机保留天数：启动时读一次，读不到用 7（S23）
void loadKeepDays()

// 门店设置的全局强调色（S25）
void loadAccent()

// 状态、类型的名称和颜色（S28c 数据字典）
void startDicts()

// 演示和验收环境（模拟适配器）挂布局切换按钮，正式小程序不显示（S14g）
if (adapterMode === 'mock') layoutMode.mountDemoSwitch()

function App({ children }: PropsWithChildren) {
  return children
}

export default App
