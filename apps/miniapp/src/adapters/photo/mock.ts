import { t } from '@boardgame/i18n'
import { toast } from '../platform'
import type { PhotoAdapter } from './index'

/** 后端最多收 400KB；base64 后约多三分之一 */
const MAX_CHARS = 520_000
const EDGE = 1600

const choose = () =>
  new Promise<File | undefined>((done) => {
    const input = document.createElement('input')
    input.type = 'file'
    input.accept = 'image/*'
    input.style.display = 'none'
    const finish = (file?: File) => {
      input.remove()
      done(file)
    }
    input.onchange = () => finish(input.files?.[0])
    input.addEventListener('cancel', () => finish())
    document.body.appendChild(input) // 不挂到页面上，有的 iOS 选完照片没有反应
    input.click()
  })

const open = (file: File) =>
  new Promise<HTMLImageElement | undefined>((done) => {
    const url = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      URL.revokeObjectURL(url)
      done(img)
    }
    img.onerror = () => {
      URL.revokeObjectURL(url)
      done(undefined)
    }
    img.src = url
  })

/** H5：系统的文件选择框（手机上可以直接拍照）。重新画一遍，缩小并去掉拍摄地点等附加信息。 */
export const mockPhoto: PhotoAdapter = {
  async pick() {
    const file = await choose()
    if (!file) return undefined
    const img = await open(file)
    if (!img) {
      toast(t('这张图片打不开，请换一张'))
      return undefined
    }
    for (let edge = EDGE; edge >= 600; edge -= 250) {
      const k = Math.min(1, edge / Math.max(img.naturalWidth, img.naturalHeight))
      const canvas = document.createElement('canvas')
      canvas.width = Math.round(img.naturalWidth * k)
      canvas.height = Math.round(img.naturalHeight * k)
      const pen = canvas.getContext('2d')
      if (!pen) break
      pen.fillStyle = '#fff' // 透明的图片转成 JPEG 会变黑
      pen.fillRect(0, 0, canvas.width, canvas.height)
      pen.drawImage(img, 0, 0, canvas.width, canvas.height)
      const out = canvas.toDataURL('image/jpeg', 0.78)
      if (out.length <= MAX_CHARS) return out
    }
    toast(t('这张图片太大，请换一张'))
    return undefined
  }
}
