// S35 结算分数的填写过程（GAM-18）：没填不当 0、键盘输入、改人数、同分数字作废
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addRound, alive, dropRound, fillZero, filled, firstGap, itemDone, lead, loses, newDraft, keyOf, latest, onceFor, paint, press, put, read, resize, taken, toInput, toMatch, touched, TTL_MS } from '../src/services/scoreSheet.ts'

const base = { name: 'x', how: 'x', refs: ['R1'], art: null }
const points = { ...base, kind: 'POINTS', key: 'p', min: -20, max: 120 }
const check = { ...base, kind: 'CHECK', key: 'c', points: 3 }
const choice = { ...base, kind: 'CHOICE', key: 'o', options: [{ key: 'none', label: '没有', points: 0, max_players: null }, { key: 'first', label: '第一', points: 4, max_players: 1 }] }
const set = { ...base, kind: 'SET', key: 's', symbols: ['a', 'b', 'c'], symbol_art: [], per_set: 7, max: 20 }
const sheet = { id: '1', name: '测试', mode: 'ONCE', items: [points, check, choice, set], counts: [2, 3, 4], players: null, art: [{ name: 'a', src: 'x' }], end: null }
const start = (n) => newDraft(sheet, n)

test('草稿不存图片；人数默认用本桌人数，没有就取最少人数', () => {
  assert.equal('art' in start().sheet, false)
  assert.equal(start().colors.length, 2)
  assert.equal(newDraft({ ...sheet, players: 4 }).colors.length, 4)
})

test('没填和填 0 不一样；成套符号每种都填了才算填完', () => {
  let d = put(start(2), 0, points, 0)
  assert.equal(filled(points, d.rounds[0][0].p), true)
  assert.equal(filled(points, d.rounds[0][1].p), false)
  d = put(put(d, 0, set, 2, 0), 0, set, 0, 2)
  assert.equal(filled(set, d.rounds[0][0].s), false)
  assert.equal(read(set, d.rounds[0][0].s, 0), 2)
  assert.equal('s' in toInput(d).rounds[0][0], false)
  assert.deepEqual(toInput(put(d, 0, set, 1, 1)).rounds[0][0].s, [2, 1, 0])
})

test('键盘：刚选中按数字是重填，接着按是续写，超出范围停在边上', () => {
  assert.equal(press(points, 12, '5', true), 5)
  assert.equal(press(points, 5, '4', false), 54)
  assert.equal(press(points, 54, '9', false), 120)
  assert.equal(press(points, 54, 'del', false), 5)
  assert.equal(press(points, 54, 'del', true), null)
  assert.equal(press(points, 5, 'del', false), null)
  assert.equal(press(points, null, 'inc', true), 1)
  assert.equal(press(points, -1, '2', false), -12)
  assert.equal(press(points, 6, 'neg', false), -6)
  assert.equal(press(set, 0, 'dec', false), 0)
})

test('其余的都是 0 只补没填的', () => {
  let d = fillZero(put(start(2), 1, points, 7), points)
  assert.deepEqual(d.rounds[0].map((r) => r.p), [0, 7])
  d = fillZero(put(d, 0, set, 3, 1), set)
  assert.deepEqual(d.rounds[0].map((r) => r.s), [[0, 3, 0], [0, 0, 0]])
  assert.equal(itemDone(d, set), true)
})

test('第一个没填的格子', () => {
  let d = fillZero(start(2), points)
  assert.deepEqual(firstGap(d), { round: 0, item: 1, player: 0, part: 0 })
  d = put(put(put(put(d, 0, check, true), 1, check, false), 0, choice, 'first'), 1, choice, 'none')
  d = put(d, 0, set, 1, 0)
  assert.deepEqual(firstGap(d), { round: 0, item: 3, player: 0, part: 1 })
  assert.equal(firstGap(fillZero(d, set)), undefined)
})

test('只能一个人选的选项，被选后别人不能再选，自己不受影响', () => {
  const rows = put(start(2), 0, choice, 'first').rounds[0]
  assert.equal(taken(rows, choice, 'first', 1), true)
  assert.equal(taken(rows, choice, 'first', 0), false)
  assert.equal(taken(rows, choice, 'none', 1), false)
})

test('改人数：保留前面的，会清掉填过的要提醒，新来的颜色不重复', () => {
  const d = put(start(3), 2, points, 5)
  assert.equal(loses(d, 2), true)
  assert.equal(loses(put(start(3), 0, points, 5), 2), false)
  const more = resize(paint(resize(d, 2), 1, '绿'), 4)
  assert.equal(new Set(more.colors).size, 4)
  assert.equal(touched(resize(d, 2)), false)
})

test('颜色：再点取消，别人在用的换过来', () => {
  const d = paint(start(2), 0, '蓝')
  assert.deepEqual(d.colors, ['蓝', null])
  assert.deepEqual(paint(d, 0, '蓝').colors, [null, null])
})

test('改了数量或加一轮，之前填的同分数字作废', () => {
  const d = { ...start(2), ties: { t: [1, 2] } }
  assert.deepEqual(put(d, 0, points, 1).ties, {})
  assert.deepEqual(addRound(d).ties, {})
  assert.equal(addRound(d).round, 1)
})

test('比第二名多几分：低分获胜也对，同分不显示', () => {
  const r = (totals, winners) => ({ winners, players: totals.map((total) => ({ total })) })
  assert.equal(lead(r([59, 55, 40], [0])), 4)
  assert.equal(lead(r([67, 43, 50], [1])), 7)
  assert.equal(lead(r([42, 42], [1])), undefined)
  assert.equal(lead(r([42, 42], [0, 1])), undefined)
})

test('填到一半的内容保留 7 天，连同当时的计分表；过期和坏数据丢掉（S35-AC-14）', () => {
  const d = put(start(2), 0, points, 9)
  const got = alive({ a: { ...d, on: 1000 }, b: { ...d, on: 1000 - TTL_MS }, c: { on: 1000 } }, 1001)
  assert.deepEqual(Object.keys(got), ['a'])
  assert.equal(got.a.sheet.id, '1')
  assert.equal(got.a.rounds[0][0].p, 9)
})

test('两次到店玩同一款分开存；取不到计分表时用最近填的那份（S35 §4.4）', () => {
  const at = (visit, v) => put({ ...start(2), sheet: { ...start(2).sheet, seat_id: visit } }, 0, points, v)
  const all = { [keyOf('e', 'old')]: { ...at('old', 1), on: 1 }, [keyOf('e', 'new')]: { ...at('new', 2), on: 2 }, [keyOf('e2', 'x')]: { ...at('x', 3), on: 9 } }
  assert.equal(latest(all, 'e', 3).rounds[0][0].p, 2)
  assert.equal(latest(all, 'e', TTL_MS - 1, 'old').rounds[0][0].p, 1)
  assert.equal(latest(all, 'e', 3, 'none'), undefined)
  assert.equal(latest(all, 'e', 7 * 3600 * 1000), undefined)
  assert.equal(toMatch(at('old', 1), false).seat_id, 'old')
})

test('多记的一轮可以删掉，回到上一轮，前面填的还在', () => {
  const d = dropRound(addRound(put(start(2), 0, points, 9)))
  assert.equal(d.round, 0)
  assert.equal(d.rounds.length, 1)
  assert.equal(d.rounds[0][0].p, 9)
})

test('没收到保存结果就退出：回来再保存，选的人还在，幂等键不变；改了内容才算新的一局', () => {
  let n = 0
  const make = () => `k${++n}`
  const d = { ...put(start(3), 0, points, 9), mates: { 2: 'bob', 1: 'amy' } }
  const once = onceFor(toMatch(d, false), { body: '', key: '' }, make)
  const back = alive(JSON.parse(JSON.stringify({ a: { ...d, once, on: 1 } })), 2).a
  assert.deepEqual(toMatch(back, false).mates, [{ column: 1, user_id: 'amy' }, { column: 2, user_id: 'bob' }])
  assert.equal(onceFor(toMatch(back, false), back.once, make).key, once.key)
  assert.notEqual(onceFor(toMatch(put(back, 0, points, 8), false), back.once, make).key, once.key)
  assert.notEqual(onceFor(toMatch({ ...back, mates: {} }, false), back.once, make).key, once.key)
})

test('改人数后，之前选的同桌的人作废', () => {
  assert.deepEqual(toMatch(resize({ ...start(3), mates: { 2: 'bob' } }, 2), false).mates, [])
})
