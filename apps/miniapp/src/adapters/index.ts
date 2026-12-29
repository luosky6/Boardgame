/**
 * 适配层统一出口。页面只能从这里导入平台能力。
 * 实现由 TARO_APP_ADAPTER 在构建时决定，未知值按 mock 处理。
 */
import type { AuthAdapter } from './auth'
import { mockAuth } from './auth/mock'
import { weappAuth } from './auth/weapp'
import type { NotifyAdapter } from './notify'
import { mockNotify } from './notify/mock'
import { weappNotify } from './notify/weapp'
import type { PayAdapter } from './pay'
import { mockPay } from './pay/mock'
import { weappPay } from './pay/weapp'
import type { PhotoAdapter } from './photo'
import { mockPhoto } from './photo/mock'
import { weappPhoto } from './photo/weapp'
import type { ScanAdapter } from './scan'
import { mockScan } from './scan/mock'
import { weappScan } from './scan/weapp'
import type { TrackAdapter, TrackContext, TrackEntry, TrackProps } from './track'
import { mockTrack } from './track/mock'
import { weappTrack } from './track/weapp'

export const adapterMode: 'mock' | 'weapp' = process.env.TARO_APP_ADAPTER === 'weapp' ? 'weapp' : 'mock'
const isWeapp = adapterMode === 'weapp'

export const auth: AuthAdapter = isWeapp ? weappAuth : mockAuth
export const pay: PayAdapter = isWeapp ? weappPay : mockPay
export const photo: PhotoAdapter = isWeapp ? weappPhoto : mockPhoto
export const scan: ScanAdapter = isWeapp ? weappScan : mockScan
export const notify: NotifyAdapter = isWeapp ? weappNotify : mockNotify
export const track: TrackAdapter = isWeapp ? weappTrack : mockTrack

export { theme } from './platform/theme'
export { clipboard, confirm, layout, layoutMode, nav, realtime, request, share, sound, storage, toast } from './platform'
export type { HttpResponse, LayoutMode, MeasuredRect } from './platform'
export type { AuthAdapter, NotifyAdapter, PayAdapter, PhotoAdapter, ScanAdapter, TrackAdapter, TrackContext, TrackEntry, TrackProps }
