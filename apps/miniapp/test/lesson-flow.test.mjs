// S31 初次教学走到哪一步（S31-AC-03、04、05、10）
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { adopt, back, before, browsed, contents, kindsOf, current, demo, following, move, next, offer, queue, reached, skipped, started } from '../src/services/lessonFlow.ts'

const u = (id, stage = 'OPENING', o = {}) => ({ id, stage, kind: 'GOAL', title: id, trigger: null, roles: [], has_example: false, available: true, rev: '1', changed: false, ...o })
const units = [u('目标'), u('布置'), u('回合'), u('猫族', 'ROLE'), u('休息', 'LATER')]
const ids = (list) => list.map((x) => x.id)

test('讲完主要机制和自己的角色就停，不含用到再看和第一回合', () => {
  const list = [...units, u('第一回合', 'OPENING', { kind: 'DEMO' })]
  assert.deepEqual(ids(queue(list)), ['目标', '布置', '回合', '猫族'])
  assert.equal(move(list, { seen: {} }, '猫族', 1), undefined)
})

test('讲完后可选的第一回合：有自己角色的用角色那份，没确认的不提供', () => {
  const common = u('第一回合', 'OPENING', { kind: 'DEMO' })
  const cat = u('猫族第一回合', 'ROLE', { kind: 'DEMO' })
  assert.equal(demo(units), undefined)
  assert.equal(demo([...units, common]).id, '第一回合')
  assert.equal(demo([common, cat], 'CAT').id, '猫族第一回合')
  assert.equal(demo([common], 'CAT').id, '第一回合')
  assert.equal(demo([{ ...common, available: false }]), undefined)
  // 没选角色（店员看全部角色）：只用共用的，角色的在列表里选
  assert.equal(demo([cat]), undefined)
  assert.equal(demo([cat, common]).id, '第一回合')
})

test('跳过第一回合后，看少见情况再回来不再问；换角色或内容改过才再问', () => {
  const first = u('第一回合', 'OPENING', { kind: 'DEMO', rev: 'd1' })
  const list = [u('目标'), first, u('休息', 'LATER')]
  const me = { seen: { 目标: '1' } }
  assert.ok(offer(first, me))
  const skipped = adopt({ ...me, skipped: 'd1', at: '休息', seen: { 目标: '1', 休息: '1' } }, list)
  assert.equal(back(list, skipped), undefined)
  assert.equal(offer(first, skipped), false)
  assert.equal(offer(first, { seen: { 第一回合: 'd1' } }), false)
  assert.ok(offer({ ...first, id: '猫族第一回合', rev: 'c1' }, skipped))
  assert.equal(offer(undefined, me), false)
})

test('走第一回合时插问，回到第一回合；学到一半点开别的，看完回到那一步', () => {
  const list = [...units, u('第一回合', 'OPENING', { kind: 'DEMO' })]
  const seen = { 目标: '1', 布置: '1', 回合: '1', 猫族: '1' }
  assert.equal(current(list, { seen, at: '第一回合' }).id, '第一回合')
  assert.equal(current(list, { seen, at: '休息' }).id, '休息')
  assert.equal(back(list, { seen, at: '第一回合' }), undefined)
  assert.equal(back(list, { seen: { 目标: '1', 布置: '1' }, at: '布置' }).unit.id, '布置')
})

test('没确认的单元跳过', () => {
  const list = [u('目标'), u('猫族', 'ROLE', { available: false }), u('休息', 'LATER')]
  assert.deepEqual(ids(queue(list)), ['目标'])
})

test('主要机制被退回待确认：跳过它，下一步说明请店员讲', () => {
  const off = { available: false }
  const list = [u('目标'), u('布置', 'OPENING', off), u('休息', 'LATER', off), u('购买', 'OPENING', off), u('回合'), u('结束', 'OPENING', off)]
  assert.deepEqual(ids(queue(list)), ['目标', '回合'])
  assert.deepEqual(ids(before(list, '回合')), ['布置', '购买'])
  assert.deepEqual(before(list, '目标'), [])
  assert.deepEqual(before(list, '没有这一步'), [])
  assert.deepEqual(ids(skipped(list)), ['布置', '购买', '结束'])
})

test('换角色后保留进度，从没看过的接着学', () => {
  const seen = { 目标: '1', 布置: '1', 回合: '1', 猫族: '1' }
  assert.equal(next(units, { seen }), undefined)
  const eagle = [...units.slice(0, 3), u('鹰族', 'ROLE'), units[4]]
  assert.equal(next(eagle, { seen }).unit.id, '鹰族')
})

test('看过的改了先重看那一步，不从头开始；删掉的跳过', () => {
  const list = [u('目标'), u('布置', 'OPENING', { changed: true }), u('回合'), u('结束')]
  const got = move(list, { seen: { 目标: '1', 布置: '0', 回合: '1' } }, '回合', 1)
  assert.deepEqual([got.unit.id, got.updated], ['布置', true])
  // 正在看的被删掉：接着看没看过的
  assert.equal(current([u('目标'), u('结束')], { seen: { 目标: '1' }, at: '回合' }).unit.id, '结束')
  assert.equal(move(list, { seen: {} }, '回合', -1).unit.id, '布置')
})

test('规则库换了新版：编号变了、内容没变的按标识接上，正在看的也接上', () => {
  const list = [u('n1', 'OPENING', { rev: 'a' }), u('n2', 'OPENING', { rev: 'b' }), u('n3', 'OPENING', { rev: 'c' })]
  const me = adopt({ seen: { o1: 'a', o2: 'b', 别的角色: 'z' }, at: 'o2' }, list)
  assert.deepEqual([me.seen, me.at], [{ n1: 'a', n2: 'b', 别的角色: 'z' }, 'n2'])
  assert.equal(next(list, me).unit.id, 'n3')
  // 旧记录再多也不超过接口的上限
  const old = Object.fromEntries(Array.from({ length: 90 }, (_, i) => [`x${i}`, `r${i}`]))
  assert.ok(Object.keys(adopt({ seen: old }, list).seen).length <= 80)
})

test('章节目录：分三组，相邻同类放一章，没有的组不列（S35-AC-16）', () => {
  const list = [u('目标'), u('布置', 'OPENING', { kind: 'SETUP' }), u('布置2', 'OPENING', { kind: 'SETUP' }), u('回合', 'OPENING', { kind: 'TURN' }), u('休息', 'LATER')]
  const got = contents(list)
  assert.deepEqual(got.map((g) => g.stage), ['OPENING', 'LATER'])
  assert.deepEqual(got[0].chapters.map((c) => ids(c.units)), [['目标'], ['布置', '布置2'], ['回合']])
})

test('目录只看一类：种类按模板的顺序，跨三组一起列（S53-AC-06）', () => {
  const list = [u('回合', 'OPENING', { kind: 'TURN' }), u('布置', 'OPENING', { kind: 'SETUP' }), u('加桥', 'LATER', { kind: 'SETUP' })]
  assert.deepEqual(kindsOf(list), ['SETUP', 'TURN'])
  assert.deepEqual(contents(list.filter((x) => x.kind === 'SETUP')).map((g) => ids(g.chapters[0].units)), [['布置'], ['加桥']])
})

test('从目录打开后看下一段：只在同一组里往下，跳过没准备好的', () => {
  const list = [u('目标'), u('布置', 'OPENING', { available: false }), u('回合'), u('休息', 'LATER')]
  assert.equal(following(list, '目标').id, '回合')
  assert.equal(following(list, '回合'), undefined)
})

test('学到第几步：没开始或已学完为空', () => {
  assert.equal(reached(units, { at: '回合' }).n, 3)
  assert.equal(reached(units, {}), undefined)
})

test('从目录打开一段不改变学到第几步；只翻过目录的不算开始学（S35-AC-15）', () => {
  const me = { seen: { 目标: '1' }, at: '回合', begun: true }
  const now = browsed(me, u('休息', 'LATER'))
  assert.equal(now.at, '回合')
  assert.equal(now.seen['休息'], '1')
  assert.equal(current(units, now).n, 3)
  assert.equal(started(now), true)
  assert.equal(started(browsed({ seen: {} }, units[0])), false)
  assert.equal(started({ seen: {}, at: '回合' }), true) // 更新前学到一半的
})
