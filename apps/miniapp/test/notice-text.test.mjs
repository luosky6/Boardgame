// S22：店员站内通知按 template + payload 拼显示文字（中文与后端 title 一致，英文 / 日文随语言）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addDict, setLang } from '@boardgame/i18n'
import terms from '@boardgame/i18n/terms'
import backend from '../src/i18n/locales/backend-text.ts'
import { noticeText } from '../src/services/noticeText.ts'

addDict(terms, backend)

const n = (template, payload, title = '') => ({ template, payload, title })

test('中文与后端 title 完全一致', () => {
  setLang('zh')
  assert.equal(noticeText(n('TICKET_CREATED', { type: 'CALL', table_code: 'A3' })), 'A3 呼叫店员')
  assert.equal(noticeText(n('TICKET_CREATED', { type: 'CALL', table_code: null })), '呼叫店员')
  assert.equal(noticeText(n('TICKET_ASSIGNED', { type: 'CLEAN', table_code: 'A3' })), '指派给你：A3 清理')
  assert.equal(noticeText(n('EXCEPTION_RAISED', { type: 'DEBT', table_code: 'B1' })), '异常：B1 欠款')
  assert.equal(noticeText(n('HANDOVER_CREATED', {})), '交班：等待接班')
  assert.equal(noticeText(n('HANDOVER_ACKNOWLEDGED', {})), '已有人接班')
  assert.equal(noticeText(n('TICKET_CREATED', { type: 'NEW_TYPE' })), '工单')
})

test('英文 / 日文', () => {
  setLang('en')
  assert.equal(noticeText(n('TICKET_CREATED', { type: 'CALL', table_code: 'A3' })), 'A3 Call staff')
  assert.equal(noticeText(n('TICKET_ASSIGNED', { type: 'CLEAN', table_code: 'A3' })).startsWith('Assigned to you: A3 '), true)
  assert.equal(noticeText(n('EXCEPTION_RAISED', { type: 'DEBT', table_code: 'B1' })).startsWith('Exception: B1 '), true)
  setLang('ja')
  assert.match(noticeText(n('HANDOVER_CREATED', {})), /[ぁ-ん]|[ァ-ン]/)
  setLang('zh')
})

test('未知模板码回退到 tt(title)', () => {
  setLang('en')
  assert.equal(noticeText(n('SOMETHING_NEW', {}, '一句没有词条的话')), '一句没有词条的话')
  assert.equal(noticeText(n('SOMETHING_NEW', {}, '交班：等待接班')), noticeText(n('HANDOVER_CREATED', {})))
  setLang('zh')
})

import { noticeTarget } from '../src/services/noticeText.ts'

test('点通知的跳转目标', () => {
  assert.equal(noticeTarget('TICKET_CREATED'), 'tickets')
  assert.equal(noticeTarget('TICKET_ASSIGNED'), 'tickets')
  assert.equal(noticeTarget('EXCEPTION_RAISED'), 'exceptions')
  assert.equal(noticeTarget('HANDOVER_CREATED'), 'handover')
  assert.equal(noticeTarget('SOMETHING_ELSE'), undefined)
})
