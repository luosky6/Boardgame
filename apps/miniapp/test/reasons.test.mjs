// S22：后端原因 / 提示按码显示（纯函数）。中文显示与后端原文逐字一致，没有码回退翻译原文，英文日文按码翻译。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addDict, setLang } from '@boardgame/i18n'
import terms from '@boardgame/i18n/terms'
import common from '../src/i18n/locales/common.ts'
import staffA from '../src/i18n/locales/staff-a.ts'
import staffB from '../src/i18n/locales/staff-b.ts'
import dict from '../src/i18n/locales/reason-codes.ts'
import { deletionReasons, detailedErrorText, placeWarnings, reasonText } from '../src/services/reasons.ts'

addDict(terms, common, staffA, staffB, dict)

// 每条：后端原文（与 backend/tests 里断言的一致）、说明码、参数、英文、日文
const CASES = [
  ['你还是门店员工，请先让店长解除员工身份', 'IAM_STAFF_ACTIVE', {}, 'You are still a staff member. Ask the store manager to remove your staff access first.', 'まだ店舗スタッフとして登録されています。先に店長にスタッフ権限を解除してもらってください。'],
  ['你正在计时中，请先到前台结账再注销', 'SES_PLAYING', {}, 'Your timer is still running. Please check out at the front desk before deleting your account.', 'タイマーが作動中です。先にフロントで会計してからアカウントを削除してください。'],
  ['这是《卡坦》的扩展，本桌还没有登记基础版', 'EXPANSION_NO_BASE', { base: '卡坦' }, 'This is an expansion for “卡坦”, but the base game is not registered at this table yet.', 'これは「卡坦」の拡張です。このテーブルにはまだ基本セットが登録されていません。'],
  ['这是扩展，本桌还没有登记可以搭配的基础版', 'EXPANSION_NO_PARTNER', {}, 'This is an expansion, but no compatible base game is registered at this table yet.', 'これは拡張です。このテーブルにはまだ組み合わせられる基本セットが登録されていません。']
]

test('原因按码显示：中文与原文逐字一致，英文日文翻译，作品名原样', () => {
  for (const [text, code, params, en, ja] of CASES) {
    const item = { code, params }
    setLang('zh')
    assert.equal(reasonText(item, text), text)
    setLang('en')
    assert.equal(reasonText(item, text), en)
    setLang('ja')
    assert.equal(reasonText(item, text), ja)
  }
  setLang('zh')
})

test('没有码（旧后端、未编码的检查）回退翻译原文；没有译文显示原文', () => {
  for (const [text, , , en, ja] of CASES) {
    setLang('zh')
    assert.equal(reasonText(null, text), text)
    setLang('en')
    assert.equal(reasonText(undefined, text), en)
    assert.equal(reasonText({ code: null, params: {} }, text), en)
    assert.equal(reasonText({ code: 'UNKNOWN_CODE' }, text), en)
    setLang('ja')
    assert.equal(reasonText(null, text), ja)
  }
  setLang('en')
  assert.equal(reasonText(null, '还有未结清的欠款'), '还有未结清的欠款')
  setLang('zh')
})

test('注销原因列表按下标对应；placeWarnings 同理', () => {
  const details = {
    reasons: ['你还是门店员工，请先让店长解除员工身份', '还有未结清的欠款'],
    reason_items: [{ code: 'IAM_STAFF_ACTIVE', params: {} }, { code: null, params: {} }]
  }
  setLang('zh')
  assert.deepEqual(deletionReasons(details), details.reasons)
  setLang('ja')
  assert.deepEqual(deletionReasons(details), [CASES[0][4], '还有未结清的欠款'])
  assert.deepEqual(deletionReasons(undefined), [])
  // 旧后端没有 reason_items
  assert.deepEqual(deletionReasons({ reasons: details.reasons }), [CASES[0][4], '还有未结清的欠款'])
  setLang('en')
  const out = { warnings: [CASES[2][0]], warning_items: [{ code: 'EXPANSION_NO_BASE', params: { base: '卡坦' } }] }
  assert.deepEqual(placeWarnings(out), [CASES[2][3]])
  assert.deepEqual(placeWarnings({ warnings: [CASES[3][0]] }), [CASES[3][3]])
  setLang('zh')
})

test('库存状态不能登记在桌、桌被预约预留：中文用后端原文，英文日文按 details 拼', () => {
  setLang('zh')
  assert.equal(detailedErrorText('GAM_COPY_NOT_PLACEABLE', { status: 'INSPECTION' }), undefined)
  assert.equal(detailedErrorText('GAM_COPY_NOT_RENTABLE', { status: 'RENTED' }), undefined)
  assert.equal(detailedErrorText('SES_TABLE_HELD', { at: '19:00', party_size: 4 }), undefined)
  setLang('en')
  assert.equal(detailedErrorText('GAM_COPY_NOT_PLACEABLE', { status: 'INSPECTION' }), 'This copy cannot be placed at a table (status: Under inspection).')
  assert.equal(detailedErrorText('GAM_COPY_NOT_PLACEABLE', { status: 'RENTED' }), 'This copy cannot be placed at a table (status: Rented out).')
  assert.equal(detailedErrorText('GAM_COPY_NOT_RENTABLE', { status: 'RENTED' }), 'This copy cannot be rented out (status: Rented out).')
  assert.equal(detailedErrorText('SES_TABLE_HELD', { at: '19:00', party_size: 1 }), 'This table is reserved at 19:00 (1 player). Continue check-in?')
  assert.equal(detailedErrorText('SES_TABLE_HELD', { at: '19:00', party_size: 4 }), 'This table is reserved at 19:00 (4 players). Continue check-in?')
  setLang('ja')
  assert.equal(detailedErrorText('GAM_COPY_NOT_PLACEABLE', { status: 'MAINTENANCE' }), 'この在庫はテーブルに登録できません（状態：修理中）。')
  assert.equal(detailedErrorText('GAM_COPY_NOT_RENTABLE', { status: 'RETIRED' }), 'この在庫はレンタルできません（状態：退役済み）。')
  assert.equal(detailedErrorText('SES_TABLE_HELD', { at: '19:00', party_size: 4 }), 'このテーブルは19:00に予約済み（4名）です。登録を続けますか？')
  // 缺参数（旧后端）或别的错误码：交给按错误码翻译
  assert.equal(detailedErrorText('GAM_COPY_NOT_PLACEABLE', { status: 'ON_SHELF' }), undefined)
  assert.equal(detailedErrorText('GAM_COPY_NOT_RENTABLE', {}), undefined)
  assert.equal(detailedErrorText('SES_TABLE_HELD', {}), undefined)
  assert.equal(detailedErrorText('OTHER', { at: '19:00', party_size: 4 }), undefined)
  setLang('zh')
})
