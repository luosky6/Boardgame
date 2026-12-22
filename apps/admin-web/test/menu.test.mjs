// S28b：菜单登记、失败回退、语言回退（AC-09、AC-11）
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { pickText } from '@boardgame/i18n'
import { clearMenuCache, knownMenus, loadMenus } from '../src/menu.ts'

const store = () => {
  const data = new Map()
  return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, v), removeItem: (k) => data.delete(k) }
}
const item = (code) => ({ code, title: code })
const fail = async () => {
  throw new Error('网络错误')
}

test('没登记页面的菜单跳过并警告', (t) => {
  const warn = t.mock.method(console, 'warn', () => {})
  assert.deepEqual(knownMenus([item('M-01'), item('M-99'), item('toString')]).map((m) => m.code), ['M-01'])
  assert.equal(warn.mock.callCount(), 2)
})

test('AC-11 接口失败：用同一个人上次成功的；没有或换了人就报错', async () => {
  const s = store()
  await assert.rejects(loadMenus(fail, s, 'u1'), /网络错误/)
  await loadMenus(async () => [item('M-09')], s, 'u1')
  assert.deepEqual((await loadMenus(fail, s, 'u1')).map((m) => m.code), ['M-09'])
  await assert.rejects(loadMenus(fail, s, 'u2'), /网络错误/)
  clearMenuCache(s)
  await assert.rejects(loadMenus(fail, s, 'u1'), /网络错误/)
  s.setItem('admin.menus', '{坏的')
  await assert.rejects(loadMenus(fail, s, 'u1'), /网络错误/)
})

test('AC-09 按语言取名称，没填的显示中文', () => {
  const v = { zh: '财务', en: 'Finance', ja: ' ' }
  assert.equal(pickText(v, 'zh'), '财务')
  assert.equal(pickText(v, 'en'), 'Finance')
  assert.equal(pickText(v, 'ja'), '财务')
  assert.equal(pickText({ zh: '财务', en: null }, 'en'), '财务')
})
