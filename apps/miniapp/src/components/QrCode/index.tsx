import { View } from '@tarojs/components'
import makeQr from 'qrcode-generator'
import { useMemo } from 'react'

interface Props {
  text: string
  /** 边长（px），按模块数取整 */
  size?: number
}

/**
 * 跨端二维码：用 View 拼出来，不依赖 canvas。每行把连续的深色模块合并成一个块，减少节点数。
 */
export default function QrCode({ text, size = 220 }: Props) {
  const rows = useMemo(() => {
    const qr = makeQr(0, 'M')
    qr.addData(text)
    qr.make()
    const n = qr.getModuleCount()
    const out: { dark: boolean; len: number }[][] = []
    for (let r = 0; r < n; r++) {
      const runs: { dark: boolean; len: number }[] = []
      for (let c = 0; c < n; c++) {
        const dark = qr.isDark(r, c)
        const last = runs[runs.length - 1]
        if (last && last.dark === dark) last.len++
        else runs.push({ dark, len: 1 })
      }
      out.push(runs)
    }
    return out
  }, [text])
  const cell = Math.max(2, Math.floor(size / rows.length))
  const quiet = cell * 4
  return (
    <View style={{ display: 'inline-block', padding: `${quiet}px`, background: '#fff' }}>
      {rows.map((runs, r) => (
        <View key={r} style={{ display: 'flex', height: `${cell}px` }}>
          {runs.map((run, i) => (
            <View
              key={i}
              style={{ width: `${cell * run.len}px`, height: `${cell}px`, background: run.dark ? '#000' : '#fff' }}
            />
          ))}
        </View>
      ))}
    </View>
  )
}
