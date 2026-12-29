/**
 * 后端「原因 / 提示」文字的显示（S22，纯函数，test/reasons.test.mjs）。
 * 后端把原因做成「说明码 + 参数」（reason_items / warning_items，与原文列表按下标对应；
 * 错误则用 details）。这里按码取模板翻译，中文显示与后端原文逐字一致；没有码（旧后端、没编码的检查）回退 tt(原文)。
 * 参数里的作品名等是业务数据，原样显示不翻译。
 */
import { dictLabel } from '@boardgame/labels'
import { getLang, t, tt } from '@boardgame/i18n'

export interface ReasonItem {
  code?: string | null
  params?: Record<string, unknown> | null
}

const str = (v: unknown): string => (v === undefined || v === null ? '' : String(v))

/** 库存不能登记在桌 / 租出的状态（后端 STATUS_TEXT）；不引用 services/games，避免和 api.ts 互相引用 */
const BLOCKED = ['INSPECTION', 'MAINTENANCE', 'RETIRED', 'RENTED']

function byCode(item: ReasonItem): string | undefined {
  const p = item.params ?? {}
  switch (item.code) {
    case 'IAM_STAFF_ACTIVE':
      return t('你还是门店员工，请先让店长解除员工身份')
    case 'SES_PLAYING':
      return t('你正在计时中，请先到前台结账再注销')
    case 'TXN_DEBT':
      return t('你还有没结清的欠款，请先付清再注销')
    case 'MBR_WALLET_LEFT':
      return t('你的储值还有余额，请先用完或到前台退款，再注销')
    case 'MBR_CARD_VALID':
      return t('你的会员卡还没到期，请到前台退卡，或到期后再注销')
    case 'TXN_ORDER_OPEN':
      return t('你还有没付清的订单，请先付清，或等订单过期后再注销')
    case 'TXN_REFUND_PENDING':
      return t('你有一笔退款还没完成，完成后才能注销')
    case 'TXN_DEPOSIT_HELD':
      return t('你的押金还没退回，退回后才能注销')
    case 'RSV_UPCOMING':
      return t('你还有没到店的预约，请先取消预约再注销')
    case 'RSV_PARTY_ACTIVE':
      return t('你还在拼团里，请先退出或取消拼团再注销')
    case 'GAM_RENTAL_OPEN':
      return t('你租借的桌游还没归还，请先到前台归还再注销')
    case 'EXPANSION_NO_BASE':
      return t('这是《{{base}}》的扩展，本桌还没有登记基础版', { base: str(p.base) })
    case 'EXPANSION_NO_PARTNER':
      return t('这是扩展，本桌还没有登记可以搭配的基础版')
    default:
      return undefined
  }
}

/** 一条原因：有码按码翻译；没有码或不认识的码翻译原文 */
export function reasonText(item: ReasonItem | null | undefined, original: string): string {
  return (item?.code ? byCode(item) : undefined) ?? tt(original)
}

/** 原文列表 + 按下标对应的说明码列表 → 显示文字列表 */
export function reasonTexts(originals: readonly string[] | null | undefined, items?: readonly ReasonItem[] | null): string[] {
  return (originals ?? []).map((text, i) => reasonText(items?.[i], text))
}

/** 注销被拦下的原因（409 IAM_DELETION_BLOCKED 的 details） */
export function deletionReasons(details: Record<string, unknown> | undefined): string[] {
  return reasonTexts(details?.reasons as string[] | undefined, details?.reason_items as ReasonItem[] | undefined)
}

/** 在桌登记的提示（扩展没有基础版等）；PlaceOut 的 warnings + warning_items */
export function placeWarnings(out: { warnings: readonly string[]; warning_items?: readonly ReasonItem[] | null }): string[] {
  return reasonTexts(out.warnings, out.warning_items)
}

/**
 * 按错误码 + details 拼文字的错误：库存当前状态不能登记在桌、桌被预约预留要二次确认。
 * 中文界面直接用后端原文（返回 undefined）；缺少参数（旧后端）也返回 undefined，由调用方按错误码翻译。
 */
export function detailedErrorText(code: string | undefined, details: Record<string, unknown> | undefined): string | undefined {
  if (getLang() === 'zh') return undefined
  if (code === 'GAM_COPY_NOT_PLACEABLE') {
    const status = str(details?.status)
    return BLOCKED.includes(status) ? t('这盒{{status}}，不能登记在桌', { status: dictLabel('gam.copy_status', status) }) : undefined
  }
  if (code === 'GAM_COPY_NOT_RENTABLE') {
    const status = str(details?.status)
    return BLOCKED.includes(status) ? t('这盒{{status}}，不能租出', { status: dictLabel('gam.copy_status', status) }) : undefined
  }
  if (code === 'SES_TABLE_HELD') {
    const at = details?.at
    const n = details?.party_size
    if (typeof at !== 'string' || typeof n !== 'number') return undefined
    return t('此桌 {{time}} 已预定（{{n}} 人），确定继续登记？', { time: at, n })
  }
  return undefined
}
