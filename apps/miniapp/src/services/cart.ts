import { t } from '@boardgame/i18n'

/** 点单购物车（纯函数，S5c）：数量 1~qty_max（后端目录给出，S23），金额只用于展示，最终以后端为准。 */

export interface CartProduct {
  id: string
  name: string
  price_fen: number
}

export type Cart = Record<string, number>

/** 单项数量设为 qty，限制在 0~max（max 取目录接口的 qty_max） */
export function setQty(cart: Cart, productId: string, qty: number, max: number): Cart {
  const next = { ...cart }
  const n = Math.max(0, Math.min(max, Math.floor(qty)))
  if (n === 0) delete next[productId]
  else next[productId] = n
  return next
}

export function cartCount(cart: Cart): number {
  return Object.values(cart).reduce((a, b) => a + b, 0)
}

export function cartTotal(cart: Cart, products: CartProduct[]): number {
  const price = new Map(products.map((p) => [p.id, p.price_fen]))
  return Object.entries(cart).reduce((sum, [id, n]) => sum + (price.get(id) ?? 0) * n, 0)
}

/** 提交给后端的条目（丢掉已经不在目录里的商品） */
export function cartItems(cart: Cart, products: CartProduct[]): Array<{ product_id: string; qty: number }> {
  const known = new Set(products.map((p) => p.id))
  return Object.entries(cart)
    .filter(([id, n]) => known.has(id) && n > 0)
    .map(([id, n]) => ({ product_id: id, qty: n }))
}

/** 按支付时机拆分提示文案 */
export function timingText(payTiming: string): string {
  return payTiming === 'IMMEDIATE' ? t('下单即付') : t('记到结账')
}
