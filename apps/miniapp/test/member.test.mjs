// S5b-T05：会员权益与会员卡的展示文案（纯函数）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { benefitText, defaultStudentValidTo, ledgerTypeText, membershipStateText, pctText } from '../src/services/memberText.ts'

test('折扣文案', () => {
  assert.equal(pctText(90), '9 折')
  assert.equal(pctText(85), '8.5 折')
})

test('权益摘要', () => {
  assert.equal(
    benefitText({
      valid_days: 30,
      time_rules: { WORKDAY: { default: { mode: 'FREE' } }, HOLIDAY: { default: { mode: 'DISCOUNT', rate_pct: 80 } } },
      daily_limit: 1,
      requires_student: true
    }),
    '有效 30 天 · 工作日免时长费 · 周末节假日时长费 8 折 · 每天限 1 人次 · 需学生资格'
  )
  assert.equal(benefitText({ valid_days: 7 }), '有效 7 天 · 暂无时长优惠')
  assert.equal(
    benefitText({ valid_days: 1, time_rules: { HOLIDAY: { default: { mode: 'NONE' }, by_table_type: { x: { mode: 'FREE' } } } } }),
    '有效 1 天 · 周末节假日部分桌型有优惠'
  )
})

test('会员卡状态与流水类型', () => {
  assert.equal(membershipStateText('VALID'), '有效')
  assert.equal(membershipStateText('X'), 'X')
  assert.equal(ledgerTypeText('SPEND', 'BONUS'), '消费（赠送）')
  assert.equal(ledgerTypeText('TOPUP', 'PRINCIPAL'), '充值')
})

test('学生资格默认有效期', () => {
  assert.equal(defaultStudentValidTo('2026-12-05'), '2027-08-31')
  assert.equal(defaultStudentValidTo('2027-03-01'), '2027-08-31')
  assert.equal(defaultStudentValidTo('2027-08-31'), '2027-08-31')
})
