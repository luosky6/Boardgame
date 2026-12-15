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

test('英文单复数：默认按 count 再按 n，也可用 by 指定参数', () => {
  I.addDict({
    '{{n}} 天': [{ one: '{{n}} day', other: '{{n}} days' }, '{{n}}日'],
    '共 {{days}} 天': [{ by: 'days', one: '{{days}} day in total', other: '{{days}} days in total' }, '合計{{days}}日']
  })
  assert.equal(I.tl('en', '{{n}} 天', { n: 1 }), '1 day')
  assert.equal(I.tl('en', '{{n}} 天', { n: 0 }), '0 days')
  assert.equal(I.tl('en', '共 {{days}} 天', { days: 1 }), '1 day in total')
  assert.equal(I.tl('en', '共 {{days}} 天', { days: 2 }), '2 days in total')
  assert.equal(I.tl('ja', '{{n}} 天', { n: 1 }), '1日')
})

test('后端系统文字：整句、模板句匹配、值是词条时一并翻译、没有则原文', () => {
  I.addDict({
    顾客取消: ['Cancelled by customer', 'お客様によるキャンセル'],
    '{{label}} 时长费 {{minutes}} 分钟': [{ by: 'minutes', one: '{{label}} time fee, {{minutes}} minute', other: '{{label}} time fee, {{minutes}} minutes' }, '{{label}} 時間料金 {{minutes}}分'],
    '租借归还{{cond}}：{{note}}': ['Rental returned, {{cond}}: {{note}}', 'レンタル返却（{{cond}}）：{{note}}'],
    缺件: ['missing parts', '欠品']
  })
  assert.equal(I.tt('顾客取消', 'en'), 'Cancelled by customer')
  assert.equal(I.tt('T1-02 时长费 90 分钟', 'en'), 'T1-02 time fee, 90 minutes')
  assert.equal(I.tt('T1-02 时长费 1 分钟', 'en'), 'T1-02 time fee, 1 minute')
  assert.equal(I.tt('租借归还缺件：少一张牌', 'ja'), 'レンタル返却（欠品）：少一张牌')
  assert.equal(I.tt('没有的句子', 'en'), '没有的句子')
  assert.equal(I.tt('顾客取消', 'zh'), '顾客取消')
  assert.equal(I.tt(null, 'en'), '')
})

test('S23 错误译文带参数：details 里的 limit 代入 {{limit}}；中文界面仍用后端原文', () => {
  assert.equal(I.translateError('RSV_WISH_TOO_MANY', '最多选 3 个', 'en', { limit: 3 }), 'You can select at most 3 titles.')
  assert.equal(I.translateError('TXN_QTY_LIMIT', '原文', 'ja', { limit: 20 }), '1商品あたりの数量は20までです。')
  assert.equal(I.translateError('IAM_PASSWORD_WEAK', '新密码至少 10 个字符', 'en', { limit: 10 }), 'The password must be at least 10 characters.')
  assert.equal(I.translateError('OPS_REGISTRATION_LOCKED', '原文', 'en', { limit: 0 }), 'A registration can only be deleted within 0 minutes of creating it (0 means it cannot be deleted).')
  assert.equal(I.translateError('DAT_RANGE', '原文', 'en', { limit: 14 }).includes('14 days'), true)
  assert.equal(I.translateError('TXN_REPORT_RANGE', '原文', 'ja', { limit: 30 }).includes('30日'), true)
  assert.equal(I.translateError('RSV_WISH_TOO_MANY', '最多选 3 个', 'zh', { limit: 3 }), '最多选 3 个')
  // 没给参数时占位原样保留，不抛错
  assert.equal(I.translateError('TXN_QTY_LIMIT', '原文', 'en'), 'The quantity of a single item cannot exceed {{limit}}.')
})

test('S23 带 limit 的错误码译文都含 {{limit}} 占位', () => {
  for (const code of ['RSV_WISH_TOO_MANY', 'TXN_QTY_LIMIT', 'IAM_PASSWORD_WEAK', 'OPS_REGISTRATION_LOCKED', 'DAT_RANGE', 'TXN_REPORT_RANGE']) {
    assert.match(errors[code][0], /\{\{limit\}\}/, code)
    assert.match(errors[code][1], /\{\{limit\}\}/, code)
  }
})

test('S23 上海时区：偏移只在这里定义，toShanghai / shanghaiYmd 按 UTC+8 换算', () => {
  assert.equal(I.SHANGHAI_OFFSET_MS, 8 * 3600 * 1000)
  const ms = Date.parse('2026-12-14T17:30:00Z') // 上海 12-15 01:30
  const d = I.toShanghai(ms)
  assert.equal(d.getUTCDate(), 15)
  assert.equal(d.getUTCHours(), 1)
  assert.equal(I.shanghaiYmd(ms), '2026-12-15')
})
