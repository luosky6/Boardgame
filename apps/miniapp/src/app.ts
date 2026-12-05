import type { PropsWithChildren } from 'react'

import '@boardgame/design-tokens/app.css'
import '@boardgame/design-tokens/nutui.css'
import './app.scss'

function App({ children }: PropsWithChildren) {
  return children
}

export default App
