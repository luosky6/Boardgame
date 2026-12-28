import assert from 'node:assert/strict'
import test from 'node:test'
import { lessonBlocks, lessonLength, lessonParts } from '../src/index.ts'

test('普通文字原样成段', () => {
  assert.deepEqual(lessonBlocks('第一句。\n\n第二句。'), [{ type: 'text', text: '第一句。' }, { type: 'text', text: '第二句。' }])
})

test('步骤、要点、提醒分组，冒号前的短名称单独取出', () => {
  const got = lessonBlocks('① 放板块：放 1 块。\n② 抽 1 块\n· 相邻：上下左右\n· 先买，再抽：都可以\n！斜着不算。')
  assert.deepEqual(got.map((b) => b.type), ['steps', 'points', 'note'])
  assert.deepEqual(got[0].items, [{ name: '放板块', text: '放 1 块。' }, { text: '抽 1 块' }])
  assert.deepEqual(got[1].items[1], { text: '先买，再抽：都可以' })
  assert.equal(got[2].text, '斜着不算。')
})

test('编号重新从①开始是另一组步骤', () => {
  assert.equal(lessonBlocks('① 甲\n② 乙\n① 丙').length, 2)
  const split = lessonBlocks('① 甲\n② 乙\n▦ 甲\n③ 丙')
  assert.deepEqual([split[0].start, split[2].start], [1, 3], '中间夹了图，接着编号')
})

test('表格和格子图：连着的行合成一个', () => {
  const [table, grid] = lessonBlocks('名次｜钱\n第1｜7000\n▦ 甲 甲 ★ 乙\n▦ · → 乙 5')
  assert.deepEqual(table.rows, [['名次', '钱'], ['第1', '7000']])
  assert.deepEqual(grid.rows[0].map((c) => c.tone), [0, 0, 'new', 1])
  assert.deepEqual(grid.rows[1].map((c) => c.tone), ['empty', 'arrow', 1, 'label'])
  const again = lessonBlocks('▦ 散 ★ 甲\n变大\n▦ 甲 甲')
  assert.deepEqual(again[2].rows[0].map((c) => c.tone), [1, 1], '后一张图里同一个字颜色不变')
})

test('字数不算示意图和标记（和后端 test_texts 同一例）', () => {
  assert.equal(lessonLength('① 放一块。\n▦ 甲 ★ 乙\n· 名次｜钱\n！斜着不算'), 11)
})

test('动画：连着的行是一段，写法不对的当普通文字', () => {
  const [a, b] = lessonBlocks('▶ 牌 8 [9]@+5 (3)｜11点｜暗牌不算\n▶ 牌 8 9 3 ×｜20点｜\n▶ 格 甲 ★ 乙')
  assert.equal(a.frames.length, 2)
  assert.deepEqual(a.frames[0].items, [
    { text: '8', tone: 'label' },
    { text: '9', tone: 'label', down: true, badge: '+5' },
    { text: '3', tone: 'label', hot: true }
  ])
  assert.deepEqual([a.frames[0].out, a.frames[1].out, a.frames[1].caption], [false, true, ''])
  assert.equal(b.type !== 'scene', true)
  assert.equal(lessonLength('一段{锁}。\n▶ 牌 8｜｜'), 4, '和后端 test_scenes_and_art_names 同一例')
  assert.deepEqual(lessonParts('放{锁}上'), [{ text: '放', icon: false }, { text: '锁', icon: true }, { text: '上', icon: false }])
})

test('整张桌面：区域、牌、骰子和配件', () => {
  const [{ frames: [f] }] = lessonBlocks('▶ 桌 牌库:[?] 弃牌堆: / 你:(8),[3]@+5,骰3,#胜利点｜｜')
  assert.deepEqual(f.zones.map((r) => r.map((z) => z.name)), [['牌库', '弃牌堆'], ['你']])
  assert.deepEqual(f.items.map((x) => [x.text, x.as]), [['?', 'card'], ['8', 'card'], ['3', 'card'], ['3', 'dice'], ['胜利点', 'item']])
  assert.equal(f.items[2].badge, '+5')
})

test('动画和示意图里同一个名称颜色相同', () => {
  const [grid, scene] = lessonBlocks('▦ 甲 乙\n▶ 格 乙 ★ 甲｜｜')
  assert.deepEqual(scene.frames[0].items.map((x) => x.tone), [grid.rows[0][1].tone, 'new', grid.rows[0][0].tone])
})

test('大图：底图、坐标、圈和镜头', () => {
  const [{ frames: [f, bare] }] = lessonBlocks('▶ 图 版图 (战士)@30,40.5,8 [牌]@50,60 ◎@30,40 ⌕@30,40,2｜移动｜\n▶ 图 角色卡｜看卡｜')
  assert.equal(f.board.base, '版图')
  assert.deepEqual(f.board.spots.map((p) => [p.text, p.x, p.y, p.size, !!p.hot, !!p.down]), [['战士', 30, 40.5, 8, true, false], ['牌', 50, 60, 12, false, true]])
  assert.deepEqual(f.board.rings, [{ x: 30, y: 40, size: 14 }])
  assert.deepEqual(f.board.look, { x: 30, y: 40, zoom: 2 })
  const [{ frames: [solid] }] = lessonBlocks('▶ 图 版图 战士@30,40,8^ 板块@50,60,9_ 牌@1,2,3｜｜')
  assert.deepEqual(solid.board.spots.map((p) => [p.size, p.solid]), [[8, 'up'], [9, 'thick'], [3, undefined]], '^ 立着，_ 有厚度')
  assert.deepEqual([bare.board.base, bare.board.spots.length], ['角色卡', 0], '只看底图也可以')
})

test('突出的暗牌同时是暗牌和突出', () => {
  const [{ frames: [f] }] = lessonBlocks('▶ 桌 你:([9]),8｜｜')
  assert.deepEqual([f.items[0].text, f.items[0].down, f.items[0].hot], ['9', true, true])
})
