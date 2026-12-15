// S22：券来源说明按码显示（后台，纯函数）。中文与后端 reason 逐字一致，旧券 / 手工发券回退翻译原文。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addDict, setLang } from '@boardgame/i18n'
import terms from '@boardgame/i18n/terms'
import dict from '../src/i18n/locales/reason-codes.ts'
import { couponSourceText } from '../src/reasons.ts'

addDict(terms, dict)

// 每条：后端 reason、source_code、source_params（与 backend/tests 里断言的一致）、英文、日文
const CASES = [
  ['积分兑换：5 元券', 'POINTS_REDEEM', { name: '5 元券' }, 'Points redemption: 5 元券', 'ポイント交換：5 元券'],
  ['自动化：新客券', 'AUTOMATION', { name: '新客券' }, 'Automation: 新客券', '自動化：新客券']
]

test('来源按码显示：中文与 reason 逐字一致，英文日文翻译，规则名 / 奖励名原样', () => {
  for (const [reason, code, params, en, ja] of CASES) {
    const c = { reason, source_code: code, source_params: params }
    setLang('zh')
    assert.equal(couponSourceText(c), reason)
    setLang('en')
    assert.equal(couponSourceText(c), en)
    setLang('ja')
    assert.equal(couponSourceText(c), ja)
  }
  setLang('zh')
})

test('旧券没有码：回退翻译原文；手工发券的原因原样显示；没有原因为空', () => {
  for (const [reason, , , en, ja] of CASES) {
    setLang('zh')
    assert.equal(couponSourceText({ reason }), reason)
    setLang('en')
    assert.equal(couponSourceText({ reason, source_code: null, source_params: {} }), en)
    setLang('ja')
    assert.equal(couponSourceText({ reason }), ja)
  }
  setLang('en')
  assert.equal(couponSourceText({ reason: '店长补偿' }), '店长补偿')
  assert.equal(couponSourceText({ reason: null }), '')
  assert.equal(couponSourceText({}), '')
  setLang('zh')
})
