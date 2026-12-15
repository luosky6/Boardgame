// S5c-T05：点单购物车（纯函数）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { cartCount, cartItems, cartTotal, setQty, timingText } from '../src/services/cart.ts'

const products = [
  { id: 'a', name: '可乐', price_fen: 1000 },
  { id: 'b', name: '薯片', price_fen: 550 }
]

test('加减数量，0 时移除，不超过后端给的上限', () => {
  let c = setQty({}, 'a', 2, 99)
  c = setQty(c, 'b', 1, 99)
  assert.deepEqual(c, { a: 2, b: 1 })
  c = setQty(c, 'b', 0, 99)
  assert.deepEqual(c, { a: 2 })
  assert.equal(setQty(c, 'a', 500, 99).a, 99)
  // 店长把上限改为 20（S23-AC-05）：第 21 件被拦下
  assert.equal(setQty(c, 'a', 21, 20).a, 20)
  assert.equal(setQty(c, 'a', 1000, 999).a, 999)
})

test('合计与条目', () => {
  const c = { a: 2, b: 3, gone: 1 }
  assert.equal(cartCount(c), 6)
  assert.equal(cartTotal(c, products), 2000 + 1650)
  assert.deepEqual(cartItems(c, products), [
    { product_id: 'a', qty: 2 },
    { product_id: 'b', qty: 3 }
  ])
})

test('支付时机文案', () => {
  assert.equal(timingText('IMMEDIATE'), '下单即付')
  assert.equal(timingText('AT_CHECKOUT'), '记到结账')
})
