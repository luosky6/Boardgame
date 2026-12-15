import makeQr from 'qrcode-generator'
import { useMemo } from 'react'
import { useT } from '../i18n'

/** 二维码图片（GIF data URL），用于后台登录码、邀请码、桌位标签打印 */
export function qrDataUrl(text: string, cell = 6) {
  const qr = makeQr(0, 'M')
  qr.addData(text)
  qr.make()
  return qr.createDataURL(cell, cell * 4)
}

export function Qr({ text, cell = 6 }: { text: string; cell?: number }) {
  const { t } = useT()
  const src = useMemo(() => qrDataUrl(text, cell), [text, cell])
  return <img src={src} alt={t('二维码')} style={{ imageRendering: 'pixelated', display: 'block' }} />
}
