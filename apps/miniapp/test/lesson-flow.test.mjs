// S31 初次教学走到哪一步（S31-AC-03、04、05、10）
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { adopt, current, move, next, queue } from '../src/services/lessonFlow.ts'

const u = (id, stage = 'OPENING', o = {}) => ({ id, stage, kind: 'GOAL', title: id, trigger: null, roles: [], has_example: false, available: true, rev: '1', changed: false, ...o })
const units = [u('目标'), u('布置'), u('回合'), u('猫族', 'ROLE'), u('休息', 'LATER')]
const ids = (list) => list.map((x) => x.id)

test('边玩边学讲完开局前和角色就停；完整教学接着讲用到再看', () => {
  assert.deepEqual(ids(queue(units, false)), ['目标', '布置', '回合', '猫族'])
  assert.deepEqual(ids(queue(units, true)), ['目标', '布置', '回合', '猫族', '休息'])
  assert.equal(move(units, { full: false, seen: {} }, '猫族', 1), undefined)
  assert.equal(move(units, { full: true, seen: {} }, '猫族', 1).unit.id, '休息')
})

test('没确认的单元跳过', () => {
  const list = [u('目标'), u('猫族', 'ROLE', { available: false }), u('休息', 'LATER')]
  assert.deepEqual(ids(queue(list, true)), ['目标', '休息'])
})

test('换讲法、换角色后保留进度，从没看过的接着学', () => {
  const seen = { 目标: '1', 布置: '1', 回合: '1', 猫族: '1' }
  assert.equal(next(units, { full: false, seen }), undefined)
  assert.deepEqual([next(units, { full: true, seen }).unit.id, next(units, { full: true, seen }).n], ['休息', 5])
  const eagle = [...units.slice(0, 3), u('鹰族', 'ROLE'), units[4]]
  assert.equal(next(eagle, { full: false, seen }).unit.id, '鹰族')
})

test('看过的改了先重看那一步，不从头开始；删掉的跳过', () => {
  const list = [u('目标'), u('布置', 'OPENING', { changed: true }), u('回合'), u('结束')]
  const got = move(list, { full: false, seen: { 目标: '1', 布置: '0', 回合: '1' } }, '回合', 1)
  assert.deepEqual([got.unit.id, got.updated], ['布置', true])
  // 正在看的被删掉：接着看没看过的
  assert.equal(current([u('目标'), u('结束')], { full: false, seen: { 目标: '1' }, at: '回合' }).unit.id, '结束')
  assert.equal(move(list, { full: false, seen: {} }, '回合', -1).unit.id, '布置')
})

test('规则库换了新版：编号变了、内容没变的按标识接上，正在看的也接上', () => {
  const list = [u('n1', 'OPENING', { rev: 'a' }), u('n2', 'OPENING', { rev: 'b' }), u('n3', 'OPENING', { rev: 'c' })]
  const me = adopt({ full: false, seen: { o1: 'a', o2: 'b', 别的角色: 'z' }, at: 'o2' }, list)
  assert.deepEqual([me.seen, me.at], [{ n1: 'a', n2: 'b', 别的角色: 'z' }, 'n2'])
  assert.equal(next(list, me).unit.id, 'n3')
  // 旧记录再多也不超过接口的上限
  const old = Object.fromEntries(Array.from({ length: 90 }, (_, i) => [`x${i}`, `r${i}`]))
  assert.ok(Object.keys(adopt({ full: false, seen: old }, list).seen).length <= 80)
})
