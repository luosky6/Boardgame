import { useQuery } from '@tanstack/react-query'
import { useRef } from 'react'
import { Button, MessagePlugin } from 'tdesign-react'
import { api, unwrap } from '../api'
import { useWrite } from '../pages/common'

/** 门店 logo（侧栏左上角品牌标）；没上传时显示占位「桌」。 */
export function BrandMark({ size = 30 }: { size?: number }) {
  const { data } = useQuery({ queryKey: ['store'], queryFn: () => unwrap(api.GET('/api/v1/str/store')) })
  const style = { width: size, height: size }
  return data?.logo_url ? (
    <img className='app-brand__mark app-brand__mark--img' style={style} src={data.logo_url} alt='' />
  ) : (
    <span className='app-brand__mark' style={style}>
      桌
    </span>
  )
}

const MAX_SIDE = 256
const MAX_BYTES = 300 * 1024

/** 读图片 → 等比缩到最长边 256 → 导出 PNG（过大再试 WebP）。 */
async function toDataUrl(file: File): Promise<string> {
  const bmp = await createImageBitmap(file)
  const k = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(bmp.width * k)
  canvas.height = Math.round(bmp.height * k)
  canvas.getContext('2d')!.drawImage(bmp, 0, 0, canvas.width, canvas.height)
  const png = canvas.toDataURL('image/png')
  if (png.length * 0.75 <= MAX_BYTES) return png
  return canvas.toDataURL('image/webp', 0.9)
}

/** 门店页里的 logo 设置：预览、上传、恢复默认。 */
export function LogoField() {
  const input = useRef<HTMLInputElement>(null)
  const { data } = useQuery({ queryKey: ['store'], queryFn: () => unwrap(api.GET('/api/v1/str/store')) })
  const upload = useWrite((data_url: string) => unwrap(api.PUT('/api/v1/str/store/logo', { body: { data_url } })), [['store']], 'logo 已更新')
  const clear = useWrite(() => unwrap(api.DELETE('/api/v1/str/store/logo')), [['store']], '已恢复默认')
  const pick = async (f?: File) => {
    if (!f) return
    if (!/^image\/(png|jpeg|webp)$/.test(f.type)) return MessagePlugin.error('只支持 PNG、JPG、WebP 图片')
    try {
      upload.mutate(await toDataUrl(f))
    } catch {
      MessagePlugin.error('图片读取失败')
    }
  }
  return (
    <div className='logo-field'>
      <BrandMark size={56} />
      <div className='logo-field__body'>
        <div className='logo-field__title'>门店 logo</div>
        <div className='logo-field__hint'>显示在后台左上角。PNG / JPG / WebP，建议正方形，会自动缩到 256 像素以内。</div>
        <div className='logo-field__ops'>
          <Button size='small' loading={upload.isPending} onClick={() => input.current?.click()}>
            {data?.logo_url ? '更换' : '上传'}
          </Button>
          {data?.logo_url && (
            <Button size='small' variant='outline' loading={clear.isPending} onClick={() => clear.mutate(undefined)}>
              恢复默认
            </Button>
          )}
        </div>
      </div>
      <input
        ref={input}
        type='file'
        accept='image/png,image/jpeg,image/webp'
        hidden
        onChange={(e) => {
          pick(e.target.files?.[0])
          e.target.value = ''
        }}
      />
    </div>
  )
}
