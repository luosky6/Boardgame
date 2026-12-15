import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { Button, Dialog, MessagePlugin, Slider } from 'tdesign-react'
import { api, unwrap } from '../api'
import { useT } from '../i18n'
import { useWrite } from '../pages/common'

const useStore = () => useQuery({ queryKey: ['store'], queryFn: () => unwrap(api.GET('/api/v1/str/store')) })

/** 门店 logo（侧栏左上角品牌标）；没上传时显示占位「桌」。 */
export function BrandMark({ size = 36 }: { size?: number }) {
  const { t } = useT()
  const { data } = useStore()
  const style = { width: size, height: size }
  return data?.logo_url ? (
    <img className='app-brand__mark app-brand__mark--img' style={style} src={data.logo_url} alt='' />
  ) : (
    <span className='app-brand__mark' style={style}>
      {t('桌', { ctx: 'mark' })}
    </span>
  )
}

/** 侧栏品牌区：logo + 门店名 + 「管理后台」。 */
export function Brand() {
  const { t } = useT()
  const { data } = useStore()
  return (
    <div className='app-brand'>
      <BrandMark />
      <div className='app-brand__text'>
        <div className='app-brand__name' title={data?.name}>
          {data?.name ?? t('桌游店')}
        </div>
        <div className='app-brand__sub'>{t('管理后台')}</div>
      </div>
    </div>
  )
}

const OUT_MAX = 256
const MAX_BYTES = 300 * 1024
const STAGE = 360

type Crop = { x: number; y: number; size: number } // 图片原始像素

/** 把选中的正方形画到画布上，最长 256 像素。 */
function render(img: HTMLImageElement, c: Crop, canvas: HTMLCanvasElement, side: number) {
  canvas.width = side
  canvas.height = side
  const ctx = canvas.getContext('2d')!
  ctx.clearRect(0, 0, side, side)
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(img, c.x, c.y, c.size, c.size, 0, 0, side, side)
}

function toDataUrl(img: HTMLImageElement, c: Crop): string {
  const canvas = document.createElement('canvas')
  render(img, c, canvas, Math.min(OUT_MAX, Math.round(c.size)))
  const png = canvas.toDataURL('image/png')
  return png.length * 0.75 <= MAX_BYTES ? png : canvas.toDataURL('image/webp', 0.9)
}

/** 裁切弹窗：拖动方框选位置，拖右下角或滑块调大小，只能是正方形。 */
function CropDialog({ src, onCancel, onDone }: { src: string; onCancel: () => void; onDone: (dataUrl: string) => void }) {
  const { t } = useT()
  const [img, setImg] = useState<HTMLImageElement>()
  const [crop, setCrop] = useState<Crop>()
  const small = useRef<HTMLCanvasElement>(null)
  const big = useRef<HTMLCanvasElement>(null)
  const drag = useRef<{ mode: 'move' | 'resize'; px: number; py: number; start: Crop }>(undefined)

  useEffect(() => {
    const i = new Image()
    i.onload = () => {
      const side = Math.min(i.naturalWidth, i.naturalHeight) * 0.8
      setImg(i)
      setCrop({ x: (i.naturalWidth - side) / 2, y: (i.naturalHeight - side) / 2, size: side })
    }
    i.src = src
  }, [src])
  useEffect(() => {
    if (img && crop && small.current && big.current) {
      render(img, crop, small.current, 72)
      render(img, crop, big.current, 112)
    }
  }, [img, crop])

  if (!img || !crop) return null
  const W = img.naturalWidth
  const H = img.naturalHeight
  const k = STAGE / Math.max(W, H) // 原图像素 → 屏幕像素
  const minSide = Math.min(32, W, H)
  const clamp = (c: Crop): Crop => {
    const size = Math.max(minSide, Math.min(c.size, W, H))
    return { size, x: Math.max(0, Math.min(c.x, W - size)), y: Math.max(0, Math.min(c.y, H - size)) }
  }
  const down = (mode: 'move' | 'resize') => (e: ReactPointerEvent) => {
    e.stopPropagation()
    ;(e.currentTarget as Element).setPointerCapture(e.pointerId)
    drag.current = { mode, px: e.clientX, py: e.clientY, start: crop }
  }
  const move = (e: ReactPointerEvent) => {
    const d = drag.current
    if (!d) return
    const dx = (e.clientX - d.px) / k
    const dy = (e.clientY - d.py) / k
    if (d.mode === 'move') setCrop(clamp({ ...d.start, x: d.start.x + dx, y: d.start.y + dy }))
    else {
      const size = Math.min(d.start.size + Math.max(dx, dy), W - d.start.x, H - d.start.y)
      setCrop(clamp({ ...d.start, size }))
    }
  }
  const zoom = (pct: number) => {
    const size = (Math.min(W, H) * pct) / 100
    const cx = crop.x + crop.size / 2
    const cy = crop.y + crop.size / 2
    setCrop(clamp({ size, x: cx - size / 2, y: cy - size / 2 }))
  }

  return (
    <Dialog visible header={t('裁切 logo')} width={440} onClose={onCancel} confirmBtn={t('使用这个区域')} onConfirm={() => onDone(toDataUrl(img, crop))}>
      <div
        className='logo-crop'
        style={{ width: W * k, height: H * k }}
        onPointerMove={move}
        onPointerUp={() => (drag.current = undefined)}
        onPointerCancel={() => (drag.current = undefined)}
      >
        <img src={src} alt='' />
        <div className='logo-crop__box' style={{ left: crop.x * k, top: crop.y * k, width: crop.size * k, height: crop.size * k }} onPointerDown={down('move')}>
          <span className='logo-crop__handle' onPointerDown={down('resize')} />
        </div>
      </div>
      <div style={{ marginTop: 14 }}>
        <Slider min={Math.ceil((minSide / Math.min(W, H)) * 100)} max={100} value={Math.round((crop.size / Math.min(W, H)) * 100)} onChange={(v) => zoom(Number(v))} />
      </div>
      <div className='logo-crop__preview'>
        <canvas ref={small} />
        <canvas ref={big} />
        <span>{t('拖动方框选择位置，拖右下角或滑块调整大小；只保留图形、去掉文字会更清楚。')}</span>
      </div>
    </Dialog>
  )
}

/** 门店页里的 logo 设置：预览、上传（先裁切）、恢复默认。 */
export function LogoField() {
  const { t } = useT()
  const input = useRef<HTMLInputElement>(null)
  const [src, setSrc] = useState<string>()
  const { data } = useStore()
  const upload = useWrite((data_url: string) => unwrap(api.PUT('/api/v1/str/store/logo', { body: { data_url } })), [['store']], t('logo 已更新'))
  const clear = useWrite(() => unwrap(api.DELETE('/api/v1/str/store/logo')), [['store']], t('已恢复默认'))
  const close = () => {
    if (src) URL.revokeObjectURL(src)
    setSrc(undefined)
  }
  const pick = (f?: File) => {
    if (!f) return
    if (!/^image\/(png|jpeg|webp)$/.test(f.type)) return MessagePlugin.error(t('只支持 PNG、JPG、WebP 图片'))
    setSrc(URL.createObjectURL(f))
  }
  return (
    <div className='logo-field'>
      <BrandMark size={56} />
      <div className='logo-field__body'>
        <div className='logo-field__title'>{t('门店 logo')}</div>
        <div className='logo-field__hint'>{t('显示在后台左上角。PNG / JPG / WebP，选好图片后裁成正方形，会自动缩到 256 像素以内。')}</div>
        <div className='logo-field__ops'>
          <Button size='small' loading={upload.isPending} onClick={() => input.current?.click()}>
            {data?.logo_url ? t('更换') : t('上传')}
          </Button>
          {data?.logo_url && (
            <Button size='small' variant='outline' loading={clear.isPending} onClick={() => clear.mutate(undefined)}>
              {t('恢复默认')}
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
      {src && (
        <CropDialog
          src={src}
          onCancel={close}
          onDone={(url) => {
            close()
            upload.mutate(url)
          }}
        />
      )}
    </div>
  )
}
