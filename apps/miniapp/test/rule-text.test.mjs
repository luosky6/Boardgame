// S29 T06：两次核对不一致时不给结论、只给依据；等待提示；外文原文的标记；三种语言。
import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { addDict, setLang } from '@boardgame/i18n'
import terms from '@boardgame/i18n/terms'
import agent from '../src/i18n/locales/agent.ts'
import assistant from '../src/i18n/locales/assistant.ts'
import { hasEntries, originalText, ruleText, waitText } from '../src/services/ruleText.ts'

addDict(terms, agent, assistant)
afterEach(() => setLang('zh'))

const m = (result, o = {}) => ({ result, conclusion: '', answer: '后端的中文说明', cites: [], ...o })
const RESULTS = ['NOT_IN_RULES', 'UNCLEAR', 'OFF_TOPIC', 'TEACH', 'UNSURE', 'ERROR']

test('有答案时原样显示结论和说明', () => {
  const r = m('ANSWERED', { conclusion: '后退 4 格', answer: '货物不会丢。', cites: ['规则书第 4 页'] })
  assert.deepEqual(ruleText(r, false), { fixed: false, title: '后退 4 格', text: '货物不会丢。' })
  assert.equal(hasEntries(r), true)
})

test('两次不一致：不给结论，能打开依据；没有依据就不提条目；顾客和店员说法不同', () => {
  const r = m('UNSURE', { cites: ['规则书第 4 页', '规则书第 1 页'] })
  const [customer, staff] = [ruleText(r, false), ruleText(r, true)]
  assert.equal(customer.fixed && customer.title, '两次核对的结果不一样')
  assert.match(customer.text, /规则条目.*店员/)
  assert.match(staff.text, /答复顾客/)
  assert.equal(hasEntries(r), true)
  const none = m('UNSURE')
  assert.equal(hasEntries(none), false)
  for (const s of [true, false]) assert.doesNotMatch(ruleText(none, s).text, /条目/)
})

test('没有答案的各种结果在三种语言里都有文字，外语里不出现后端的中文', () => {
  for (const lang of ['zh', 'en', 'ja'])
    for (const code of RESULTS)
      for (const s of [true, false])
        for (const cites of [[], ['x']]) {
          setLang(lang)
          const r = ruleText(m(code, { cites }), s)
          assert.ok(r.fixed && r.title && r.text && r.text !== '后端的中文说明', `${lang} ${code}`)
          if (lang === 'en') assert.doesNotMatch(r.title + r.text, /[\u4e00-\u9fff]/)
        }
  assert.equal(hasEntries(m('NOT_IN_RULES', { cites: ['x'] })), false)
})

test('等待提示：规则和其他问题不同，等久了才说明原因', () => {
  assert.deepEqual(waitText(true, false), ['正在查阅规则书'])
  assert.match(waitText(true, true)[1], /再核对一遍/)
  assert.deepEqual(waitText(false, false), ['正在查询'])
  assert.equal(waitText(false, true).length, 2)
})

test('外文原文的标记', () => {
  assert.deepEqual(['EN', 'OTHER', null].map(originalText), ['英文原文', '外文原文', ''])
  setLang('en')
  assert.equal(originalText('EN'), 'Original English text')
})
