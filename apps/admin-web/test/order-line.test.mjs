// S22：订单行说明按码显示（后台，纯函数）。词典与小程序同名键译法一致。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addDict, setLang } from '@boardgame/i18n'
import terms from '@boardgame/i18n/terms'
import mini from '../../miniapp/src/i18n/locales/order-lines.ts'
import dict from '../src/i18n/locales/order-lines.ts'
import { lineText } from '../src/orderLine.ts'

addDict(terms, dict)

const CASES = [
  ['A1 时长费 130 分钟', 'SEAT_TIME_FEE', { label: 'A1', minutes: 130 }, 'A1 time fee, 130 minutes'],
  ['打折（90%）', 'DISCOUNT_RATE', { rate: 90 }, 'Discount (pay 90%)'],
  ['抹零', 'ROUND_OFF', {}, 'Rounded off'],
  ['免单', 'FREE_ORDER', {}, 'Order waived'],
  ['优惠券（满20减3）', 'COUPON', { name: '满20减3' }, 'Coupon (满20减3)'],
  ['储值充值 ¥300（赠送 ¥50）', 'TOPUP', { principal_fen: 30000, bonus_fen: 5000 }, 'Stored-value top-up CN¥300 (bonus CN¥50)'],
  ['租金', 'RENTAL_RENT', {}, 'Rent']
]

test('中文显示与 description 逐字一致，英文按码翻译', () => {
  for (const [description, code, params, en] of CASES) {
    const line = { description, desc_code: code, desc_params: params }
    setLang('zh')
    assert.equal(lineText(line), description, code)
    setLang('en')
    assert.equal(lineText(line), en, code)
  }
  setLang('zh')
})

test('旧数据没有码：整句 / 模板句翻译', () => {
  setLang('en')
  assert.equal(lineText({ description: 'A1 时长费 130 分钟', desc_code: null, desc_params: {} }), 'A1 time fee, 130 minutes')
  assert.equal(lineText({ description: '可乐 ×2', desc_code: null, desc_params: {} }), '可乐 ×2')
  setLang('zh')
})

test('后台词典的键与小程序同名键译法一致', () => {
  for (const [k, v] of Object.entries(dict)) assert.deepEqual(mini[k], v, k)
})
