/**
 * 订单行说明的显示（S22，纯函数，test/order-line.test.mjs）。
 * 后端新生成的订单行带 desc_code（模板码）+ desc_params（参数），这里按码取模板翻译；
 * 旧行没有码，回退 tt(description) 翻译后端拼好的中文句。中文显示与 description 逐字一致。
 * 名称类参数（会员卡名、券名、店长配置的活动名）是店长录入的业务数据，原样显示不翻译。
 * 后台 apps/admin-web/src/orderLine.ts 是同一份逻辑，词典两端相同（order-lines.ts）。
 */
import { formatFen, t, tt } from '@boardgame/i18n'

export interface OrderLineLike {
  description: string
  desc_code?: string | null
  desc_params?: Record<string, unknown> | null
}

export interface LineTextOptions {
  /** 时长费行的分钟数写成"x 小时 y 分"（店员结账单用），默认"N 分钟" */
  duration?: boolean
}

const str = (v: unknown): string => (v === undefined || v === null ? '' : String(v))
const num = (v: unknown): number | undefined => (typeof v === 'number' && Number.isFinite(v) ? v : undefined)

/** 订单行里的金额：整元不带小数，有零头保留（与后端 description 里的写法一致） */
function wholeMoney(fen: number): string {
  return formatFen(fen).replace(/\.00$/, '').replace(/(\.\d)0$/, '$1')
}

function durationText(total: number): string {
  const h = Math.floor(total / 60)
  const m = total % 60
  if (h === 0) return t('{{m}} 分', { m })
  return m === 0 ? t('{{h}} 小时', { h }) : t('{{h}} 小时 {{m}} 分', { h, m })
}

function byCode(line: OrderLineLike, opts: LineTextOptions): string | undefined {
  const p = line.desc_params ?? {}
  switch (line.desc_code) {
    case 'SEAT_TIME_FEE': {
      const minutes = num(p.minutes)
      if (minutes === undefined) return undefined
      if (opts.duration) return t('{{label}} 时长费 {{duration}}', { label: str(p.label), duration: durationText(minutes) })
      return t('{{label}} 时长费 {{minutes}} 分钟', { label: str(p.label), minutes })
    }
    case 'DISCOUNT_RATE':
      return t('打折（{{rate}}%）', { rate: num(p.rate) })
    case 'ROUND_OFF':
      return t('抹零', { ctx: 'line' })
    case 'FREE_ORDER':
      return t('免单', { ctx: 'line' })
    case 'MEMBER_PRICE':
      return t('{{label}} 会员优惠（{{plan}}）', { label: str(p.label), plan: str(p.plan) })
    case 'MEMBER_PRODUCT_DISCOUNT':
      return t('{{label}}会员商品折扣（{{plan}} {{pct}}%）', { label: str(p.label), plan: str(p.plan), pct: num(p.pct) })
    case 'PROMOTION':
      return `${str(p.label)} ${str(p.name)}` // 自动优惠名是店长配置的业务数据
    case 'COUPON':
      return t('优惠券（{{name}}）', { name: str(p.name) })
    case 'LINE_REVERSAL': {
      const inner: OrderLineLike = {
        description: str(p.inner_description),
        desc_code: p.inner_code === null || p.inner_code === undefined ? null : str(p.inner_code),
        desc_params: (p.inner_params as Record<string, unknown> | null | undefined) ?? null
      }
      if (inner.desc_code === 'COUPON') return t('取消优惠券（{{name}}）', { name: str(inner.desc_params?.name) })
      return t('取消{{line}}', { line: lineText(inner, opts), ctx: 'line' })
    }
    case 'MEMBERSHIP_CARD':
      return t('会员卡：{{plan}}', { plan: str(p.plan) })
    case 'TOPUP': {
      const principal = num(p.principal_fen)
      const bonus = num(p.bonus_fen) ?? 0
      if (principal === undefined) return undefined
      const principalText = wholeMoney(Math.floor(principal / 100) * 100)
      return bonus
        ? t('储值充值 {{principal}}（赠送 {{bonus}}）', { principal: principalText, bonus: wholeMoney(bonus) })
        : t('储值充值 {{principal}}', { principal: principalText })
    }
    case 'WALLET_PAY_DISCOUNT':
      return t('储值支付折扣（{{pct}}%）', { pct: num(p.pct) })
    case 'RESERVATION_DEPOSIT':
      return t('预约押金')
    case 'RENTAL_DEPOSIT':
      return t('租借押金')
    case 'RENTAL_RENT':
      return t('租金', { ctx: 'line' })
    case 'RENTAL_OVERDUE_FEE':
      return t('逾期费')
    case 'RENTAL_DAMAGE':
      return t('损坏赔偿')
    case 'RENTAL_LOST':
      return t('丢失赔偿')
    default:
      return undefined
  }
}

/** 订单行说明：有码按码翻译；没有码（旧数据）或码不认识时翻译 description */
export function lineText(line: OrderLineLike, opts: LineTextOptions = {}): string {
  if (!line.desc_code) {
    // 旧充值行没有码：金额写在中文原句里（¥300 / 赠送 ¥30），解析出来按码显示，币种符号才和其它金额一致
    const m = /^储值充值 ¥(\d+(?:\.\d+)?)(?:（赠送 ¥(\d+(?:\.\d+)?)）)?$/.exec(line.description) // i18n-exempt 旧订单行没有说明码，按后端生成的中文解析
    if (m) {
      const fen = (v: string) => Math.round(Number(v) * 100)
      const out = byCode({ description: line.description, desc_code: 'TOPUP', desc_params: { principal_fen: fen(m[1]), bonus_fen: m[2] ? fen(m[2]) : 0 } }, opts)
      if (out) return out
    }
  }
  if (!line.desc_code && opts.duration) {
    // 旧时长费行没有码：从中文原句取出座位标签和分钟数，仍按"x 小时 y 分"显示
    const m = /^(.*) 时长费 (\d+) 分钟$/.exec(line.description) // i18n-exempt 旧订单行没有说明码，按后端生成的中文解析
    if (m) return byCode({ description: line.description, desc_code: 'SEAT_TIME_FEE', desc_params: { label: m[1], minutes: Number(m[2]) } }, opts) ?? tt(line.description)
  }
  return (line.desc_code ? byCode(line, opts) : undefined) ?? tt(line.description)
}

/** 是不是优惠券行（旧数据没有码，按中文说明开头判断） */
export function isCouponLine(line: OrderLineLike): boolean {
  if (line.desc_code) return line.desc_code === 'COUPON'
  return line.description.startsWith('优惠券') // i18n-exempt 旧订单行没有说明码，按后端生成的中文判断
}

/** 支付页的券行："优惠券 · 券名"；旧数据显示翻译后的原句 */
export function couponLineText(line: OrderLineLike): string {
  if (line.desc_code === 'COUPON') return `${t('优惠券')} · ${str(line.desc_params?.name)}`
  return lineText(line)
}
