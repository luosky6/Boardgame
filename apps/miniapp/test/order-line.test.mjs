// S22：订单行说明按码显示（纯函数）。中文显示与后端 description 逐字一致，旧数据回退翻译原句。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addDict, setLang } from '@boardgame/i18n'
import terms from '@boardgame/i18n/terms'
import common from '../src/i18n/locales/common.ts'
import dict from '../src/i18n/locales/order-lines.ts'
import { couponLineText, isCouponLine, lineText } from '../src/services/orderLine.ts'

addDict(terms, common, dict)

// 每条：后端 description、desc_code、desc_params（与 backend/tests 里断言的一致），中文显示必须等于 description
const CASES = [
  ['A1 时长费 130 分钟', 'SEAT_TIME_FEE', { label: 'A1', minutes: 130 }, 'A1 time fee, 130 minutes', 'A1 時間料金 130分'],
  ['A1 时长费 1 分钟', 'SEAT_TIME_FEE', { label: 'A1', minutes: 1 }, 'A1 time fee, 1 minute', 'A1 時間料金 1分'],
  ['打折（90%）', 'DISCOUNT_RATE', { rate: 90 }, 'Discount (pay 90%)', '割引（90%支払い）'],
  ['抹零', 'ROUND_OFF', {}, 'Rounded off', '端数切り捨て'],
  ['免单', 'FREE_ORDER', {}, 'Order waived', '会計免除'],
  ['A1 会员优惠（卡F）', 'MEMBER_PRICE', { label: 'A1', plan: '卡F' }, 'A1 member benefit (卡F)', 'A1 会員特典（卡F）'],
  ['A1 会员商品折扣（卡D9 90%）', 'MEMBER_PRODUCT_DISCOUNT', { label: 'A1 ', plan: '卡D9', pct: 90 }, 'A1 Member product discount (卡D9 90%)', 'A1 会員商品割引（卡D9 90%）'],
  ['会员商品折扣（卡D9 90%）', 'MEMBER_PRODUCT_DISCOUNT', { label: '', plan: '卡D9', pct: 90 }, 'Member product discount (卡D9 90%)', '会員商品割引（卡D9 90%）'],
  ['A1 新客半价', 'PROMOTION', { label: 'A1', name: '新客半价' }, 'A1 新客半价', 'A1 新客半价'],
  ['优惠券（满20减3）', 'COUPON', { name: '满20减3' }, 'Coupon (满20减3)', 'クーポン（满20减3）'],
  ['会员卡：卡M1', 'MEMBERSHIP_CARD', { plan: '卡M1' }, 'Membership card: 卡M1', '会員カード：卡M1'],
  ['储值充值 ¥300', 'TOPUP', { principal_fen: 30000, bonus_fen: 0 }, 'Stored-value top-up CN¥300', 'チャージ CN¥300'],
  ['储值充值 ¥300（赠送 ¥50）', 'TOPUP', { principal_fen: 30000, bonus_fen: 5000 }, 'Stored-value top-up CN¥300 (bonus CN¥50)', 'チャージ CN¥300（ボーナス CN¥50）'],
  ['储值充值 ¥300（赠送 ¥50.5）', 'TOPUP', { principal_fen: 30000, bonus_fen: 5050 }, 'Stored-value top-up CN¥300 (bonus CN¥50.5)', 'チャージ CN¥300（ボーナス CN¥50.5）'],
  ['储值支付折扣（90%）', 'WALLET_PAY_DISCOUNT', { pct: 90 }, 'Stored-value payment discount (90%)', 'チャージ残高払い割引（90%）'],
  ['预约押金', 'RESERVATION_DEPOSIT', {}, 'Reservation deposit', '予約デポジット'],
  ['租借押金', 'RENTAL_DEPOSIT', {}, 'Rental deposit', 'レンタルデポジット'],
  ['租金', 'RENTAL_RENT', {}, 'Rent', 'レンタル料'],
  ['逾期费', 'RENTAL_OVERDUE_FEE', {}, 'Overdue fee', '延滞料'],
  ['损坏赔偿', 'RENTAL_DAMAGE', {}, 'Damage compensation', '破損賠償'],
  ['丢失赔偿', 'RENTAL_LOST', {}, 'Loss compensation', '紛失賠償']
]

test('中文显示与 description 逐字一致，英文日文按码翻译', () => {
  for (const [description, code, params, en, ja] of CASES) {
    const line = { description, desc_code: code, desc_params: params }
    setLang('zh')
    assert.equal(lineText(line), description, code)
    setLang('en')
    assert.equal(lineText(line), en, code)
    setLang('ja')
    assert.equal(lineText(line), ja, code)
  }
  setLang('zh')
})

test('冲回行：带被冲回行的码与参数，券的冲回行有专门译文', () => {
  const coupon = { description: '优惠券（满20减3）', desc_code: 'COUPON', desc_params: { name: '满20减3' } }
  const rev = {
    description: '取消优惠券（满20减3）',
    desc_code: 'LINE_REVERSAL',
    desc_params: { inner_code: 'COUPON', inner_params: coupon.desc_params, inner_description: coupon.description }
  }
  setLang('zh')
  assert.equal(lineText(rev), rev.description)
  setLang('en')
  assert.equal(lineText(rev), 'Coupon cancelled (满20减3)')
  // 其他被冲回的行：取消 + 被冲回行的说明（旧行没有码时用 inner_description）
  const other = {
    description: '取消抹零',
    desc_code: 'LINE_REVERSAL',
    desc_params: { inner_code: 'ROUND_OFF', inner_params: {}, inner_description: '抹零' }
  }
  setLang('zh')
  assert.equal(lineText(other), '取消抹零')
  setLang('en')
  assert.equal(lineText(other), 'Cancelled: Rounded off')
  const legacy = { description: '取消抹零', desc_code: 'LINE_REVERSAL', desc_params: { inner_code: null, inner_params: {}, inner_description: '抹零' } }
  assert.equal(lineText(legacy), 'Cancelled: Round off')
  setLang('zh')
})

test('时长费按"x 小时 y 分"显示（店员结账单），与原来的显示一致', () => {
  const at = (minutes) => ({ description: `A1 时长费 ${minutes} 分钟`, desc_code: 'SEAT_TIME_FEE', desc_params: { label: 'A1', minutes } })
  setLang('zh')
  assert.equal(lineText(at(45), { duration: true }), 'A1 时长费 45 分')
  assert.equal(lineText(at(120), { duration: true }), 'A1 时长费 2 小时')
  assert.equal(lineText(at(130), { duration: true }), 'A1 时长费 2 小时 10 分')
  setLang('en')
  assert.equal(lineText(at(130), { duration: true }), 'A1 time fee, 2 h 10 min')
  setLang('zh')
})

test('没有码（旧数据）：中文原样，其他语言按整句 / 模板句翻译，认不出的原样', () => {
  const old = (description) => ({ description, desc_code: null, desc_params: {} })
  setLang('zh')
  assert.equal(lineText(old('A1 时长费 130 分钟')), 'A1 时长费 130 分钟')
  setLang('en')
  assert.equal(lineText(old('A1 时长费 130 分钟')), 'A1 time fee, 130 minutes')
  assert.equal(lineText(old('打折（90%）')), 'Discount (pay 90%)')
  assert.equal(lineText(old('优惠券（满20减3）')), 'Coupon (满20减3)')
  assert.equal(lineText(old('取消优惠券（满20减3）')), 'Coupon cancelled (满20减3)')
  assert.equal(lineText(old('预约押金')), 'Reservation deposit')
  assert.equal(lineText(old('可乐 ×2')), '可乐 ×2')
  // 码不认识（后端比前端新）：回退原句
  assert.equal(lineText({ description: '某某费', desc_code: 'FUTURE_CODE', desc_params: {} }), '某某费')
  // 参数缺失：回退原句
  assert.equal(lineText({ description: 'A1 时长费 3 分钟', desc_code: 'SEAT_TIME_FEE', desc_params: {} }), 'A1 time fee, 3 minutes')
  setLang('zh')
})

test('优惠券行判断与支付页文字', () => {
  const withCode = { description: '优惠券（满20减3）', desc_code: 'COUPON', desc_params: { name: '满20减3' } }
  const reversal = { description: '取消优惠券（满20减3）', desc_code: 'LINE_REVERSAL', desc_params: {} }
  const legacy = { description: '优惠券（八折）', desc_code: null, desc_params: {} }
  assert.equal(isCouponLine(withCode), true)
  assert.equal(isCouponLine(reversal), false)
  assert.equal(isCouponLine(legacy), true)
  assert.equal(isCouponLine({ description: 'A1 时长费 3 分钟', desc_code: 'SEAT_TIME_FEE', desc_params: {} }), false)
  setLang('zh')
  assert.equal(couponLineText(withCode), '优惠券 · 满20减3')
  assert.equal(couponLineText(legacy), '优惠券（八折）')
  setLang('en')
  assert.equal(couponLineText(withCode), 'Coupon · 满20减3')
  assert.equal(couponLineText(legacy), 'Coupon (八折)')
  setLang('zh')
})

test('旧充值行（没有码）：按原句解析，英文日文用 CN¥，中文不变', () => {
  const old = { description: '储值充值 ¥300（赠送 ¥30）', desc_code: null, desc_params: null }
  setLang('zh')
  assert.equal(lineText(old), '储值充值 ¥300（赠送 ¥30）')
  setLang('en')
  assert.equal(lineText(old), 'Stored-value top-up CN¥300 (bonus CN¥30)')
  setLang('ja')
  assert.equal(lineText({ description: '储值充值 ¥100', desc_code: null }), 'チャージ CN¥100')
  setLang('zh')
})
