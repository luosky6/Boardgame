import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { lessonBlocks } from '@boardgame/labels'
import { TABLE_W, layoutBoard, layoutScene, spotAt } from '../src/components/LessonText/sceneLayout.ts'

const scene = (text) => layoutScene(lessonBlocks(text)[0].frames)
const find = (s, key) => s.pieces.find((p) => p.key === key)

test('同一张牌换画面时是同一件，翻开后仍在原位；退场的留在原位淡出', () => {
  const s = scene('▶ 牌 8 [9]｜｜\n▶ 牌 8 (9)｜｜\n▶ 物 胜利点｜｜')
  assert.equal(s.pieces.length, 3)
  const nine = find(s, 'card:9:1')
  assert.deepEqual([nine.at[0].x, nine.at[0].item.down], [nine.at[1].x, true])
  assert.equal(spotAt(nine, 2).state, 'after')
  assert.equal(spotAt(find(s, 'item:胜利点:1'), 0).state, 'before')
})

test('行动卡移位：同名的卡从旧位置移到新位置', () => {
  const s = scene('▶ 物 甲 乙 (丙)｜｜\n▶ 物 (丙) 甲 乙｜｜')
  assert.equal(s.pieces.length, 3)
  assert.ok(find(s, 'item:丙:1').at[1].x < find(s, 'item:丙:1').at[0].x)
})

test('放走的骰子退场，剩下的移过来补位', () => {
  const s = scene('▶ 骰 (3) (3) 5｜｜\n▶ 骰 5｜｜')
  assert.equal(spotAt(find(s, 'dice:3:1'), 1).state, 'after')
  assert.ok(find(s, 'dice:5:1').at[1].x < find(s, 'dice:5:1').at[0].x)
})

test('整张桌面：同一张牌从弃牌堆移到玩家面前，区域不动，都在桌面以内', () => {
  const s = scene('▶ 桌 牌库:[?] 弃牌堆:8 / 你:[3]｜｜\n▶ 桌 牌库:[?] 弃牌堆: / 你:[3],(8)｜｜')
  const eight = find(s, 'card:8:1')
  assert.ok(eight.at[1].y > eight.at[0].y)
  assert.deepEqual(find(s, 'zone:你').at[0], find(s, 'zone:你').at[1])
  const many = scene(`▶ 桌 牌库:[?] 弃牌堆:${'8,'.repeat(9)}9｜｜`)
  for (const p of many.pieces) assert.ok(p.at[0].x >= -0.01 && p.at[0].x + p.at[0].w <= TABLE_W + 0.01, p.key)
})

test('整张桌面：一行里有的区域放不下时，向空着的区域借宽度，文字标签不被挡住', () => {
  const s = scene('▶ 桌 打出:8 弃牌:9 伤害:#1点伤害,(#伤害加1)｜｜')
  const [a, b] = ['item:1点伤害:1', 'item:伤害加1:1'].map((k) => find(s, k).at[0])
  assert.ok(a.x + a.w <= b.x + 0.01)
  assert.ok(find(s, 'zone:伤害').at[0].w > find(s, 'zone:打出').at[0].w)
  const even = scene('▶ 桌 甲:8 乙: 丙:9｜｜')
  assert.equal(new Set(['甲', '乙', '丙'].map((n) => find(even, `zone:${n}`).at[0].w)).size, 1)
})

test('整张桌面：同样的骰子有几件时，拿走一部分，留下的不换位置', () => {
  const s = scene('▶ 桌 甲:骰3 乙:骰3 / 丙:骰3 牌库:[?],[?]｜｜\n▶ 桌 甲:骰3 乙: / 丙:骰3 牌库:[?]｜｜')
  const dice = s.pieces.filter((p) => p.kind === 'dice')
  assert.equal(dice.length, 3)
  assert.deepEqual(dice.map((p) => !!p.at[1]), [true, false, true])
  for (const p of dice) if (p.at[1]) assert.deepEqual(p.at[1], p.at[0])
})

test('轨道上的指示物会移动，格子不动', () => {
  const s = scene('▶ 轨 (魅力) · ·｜｜\n▶ 轨 · (魅力) ·｜｜')
  const m = find(s, 'marker:魅力')
  assert.ok(m.at[1].x > m.at[0].x)
  assert.equal(s.pieces.filter((p) => p.kind === 'track').length, 3)
  assert.equal(scene('▶ 轨 (3) 1｜｜').pieces.length, 2, '数字只是突出，不是指示物')
})

test('每件东西都在桌面以内', () => {
  for (const row of ['牌 ' + '[?] '.repeat(10), '格 ' + '甲 '.repeat(12), '骰 3 3 3 3 5 1 1 6', '物 ' + '标 '.repeat(12), '物 甲 乙 丙 → 丁'])
    for (const p of scene(`▶ ${row}｜｜`).pieces) assert.ok(p.at[0].x >= -0.01 && p.at[0].x + p.at[0].w <= TABLE_W + 0.01, `${row} ${p.at[0].x}`)
})

test('大图：同名的东西换了坐标就移过去，换底图时都列出来', () => {
  const s = layoutBoard(lessonBlocks('▶ 图 版图 战士@20,30 战士@40,30｜｜\n▶ 图 版图 战士@20,30 战士@70,60｜｜\n▶ 图 玩家板｜｜')[0].frames)
  assert.deepEqual(s.bases, ['版图', '玩家板'])
  assert.deepEqual(s.pieces.map((p) => p.moved), [[false, false, false], [false, true, false]])
  assert.equal(spotAt(s.pieces[1], 2).state, 'after')
})

test('整张桌面：骰子和钞票放在一起时，相同点数的骰子也不叠，一起缩小', () => {
  const [{ frames }] = lessonBlocks('▶ 桌 3号:#3号赌场,骰3,骰3,骰3,骰3 5号:#5号赌场｜｜')
  const dice = layoutScene(frames, () => true).pieces.filter((p) => p.kind === 'dice').map((p) => p.at[0]).sort((a, b) => a.x - b.x)
  assert.equal(dice.length, 4)
  for (let i = 1; i < 4; i++) assert.ok(dice[i].x >= dice[i - 1].x + dice[i - 1].w * 0.9, '不能叠成细条')
})

test('大图：放在厚板块上的东西垫高，旁边的不垫', () => {
  const [{ frames }] = lessonBlocks('▶ 图 版图 5F@20,30,8_ 大楼@20,30,7^ 战士@60,30,7^｜｜')
  const [tile, hq, man] = layoutBoard(frames).pieces.map((p) => p.at[0])
  assert.deepEqual([tile.solid, hq.solid, man.solid], ['thick', 'up', 'up'])
  assert.ok(hq.lift > 0)
  assert.deepEqual([tile.lift, man.lift], [0, 0])
})

test('大图按图片真实比例显示：量尺寸的图不能拉伸填满，否则 H5 量到的是画框自己的比例，牌会被压扁', () => {
  const source = readFileSync(new URL('../src/components/LessonText/Board.tsx', import.meta.url), 'utf8')
  const measured = source.match(/<Image [^\n]*onLoad=[^\n]*/g)
  assert.equal(measured?.length, 1)
  assert.match(measured[0], /mode='widthFix'/)
})
