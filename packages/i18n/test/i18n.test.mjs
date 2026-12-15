import assert from 'node:assert/strict'
import test from 'node:test'
import * as I from '../src/index.ts'
import errors from '../src/errors.ts'
import terms from '../src/terms.ts'

I.addDict(terms)
I.addErrorDict(errors)

test('默认中文，原文即键并做插值', () => {
  assert.equal(I.getLang(), 'zh')
  assert.equal(I.t('保存'), '保存')
  assert.equal(I.t('共 {{n}} 张', { n: 3 }), '共 3 张')
})

test('切换语言即时生效并通知订阅者', () => {
  let n = 0
  const off = I.subscribe(() => n++)
  I.setLang('en')
  assert.equal(I.t('保存'), 'Save')
  I.setLang('ja')
  assert.equal(I.t('保存'), '保存')
  assert.equal(I.t('取消'), 'キャンセル')
  I.setLang('ja')
  assert.equal(n, 2)
  off()
  I.setLang('zh')
  assert.equal(n, 2)
})

test('没有译文时显示中文原文；语境键和英文复数', () => {
  I.addDict({ '{{count}} 张桌': [{ one: '{{count}} table', other: '{{count}} tables' }, '{{count}} 卓'], '开台|按钮': ['Open', '開卓する'] })
  assert.equal(I.tl('en', '没有这个词'), '没有这个词')
  assert.equal(I.tl('en', '{{count}} 张桌', { count: 1 }), '1 table')
  assert.equal(I.tl('en', '{{count}} 张桌', { count: 3 }), '3 tables')
  assert.equal(I.tl('ja', '{{count}} 张桌', { count: 3 }), '3 卓')
  assert.equal(I.tl('en', '开台', { ctx: '按钮' }), 'Open')
  assert.equal(I.tl('en', '开台'), 'Open table')
  assert.equal(I.tl('zh', '开台', { ctx: '按钮' }), '开台')
})

test('normalizeLang 只认三种语言', () => {
  assert.equal(I.normalizeLang('en'), 'en')
  assert.equal(I.normalizeLang('fr'), 'zh')
  assert.equal(I.normalizeLang(null), 'zh')
})

test('金额按语言：分 → 人民币，不经浮点', () => {
  assert.equal(I.formatFen(1250, 'zh'), '¥12.50')
  assert.equal(I.formatFen(-5, 'en'), '-CN¥0.05')
  assert.equal(I.formatFen(100000, 'ja'), 'CN¥1000.00')
})

test('日期按上海时区、按语言', () => {
  const ts = '2026-12-15T02:30:00Z' // 上海 10:30，周二
  assert.equal(I.fmtTime(ts), '10:30')
  assert.equal(I.fmtDateWeek(ts, 'zh'), '12月15日 周二')
  assert.equal(I.fmtDateWeek(ts, 'en'), 'Tue, Dec 15')
  assert.equal(I.fmtDateWeek(ts, 'ja'), '12月15日(火)')
  assert.equal(I.fmtDateWeek('2026-12-15', 'en'), 'Tue, Dec 15')
  assert.equal(I.fmtYmd('2026-12-14T17:00:00Z'), '2026-12-15')
  assert.equal(I.fmtYearMonth(2026, 12, 'en'), 'Dec 2026')
  assert.equal(I.fmtDateTime(ts, 'en'), 'Dec 15, 10:30')
})

test('错误：中文用原文；其他语言按错误码，否则查前端词条，否则原文', () => {
  assert.equal(I.translateError('X_UNKNOWN', '后端原文', 'zh'), '后端原文')
  assert.equal(I.translateError('X_UNKNOWN', '后端原文', 'en'), '后端原文')
  assert.equal(I.translateError('NETWORK', '网络不可用，请稍后重试', 'en'), 'Network unavailable. Please try again later.')
  const [code] = Object.keys(errors)
  if (code) assert.equal(I.translateError(code, '原文', 'ja'), errors[code][1])
})
