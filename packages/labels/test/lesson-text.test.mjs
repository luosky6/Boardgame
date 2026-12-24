import assert from 'node:assert/strict'
import test from 'node:test'
import { lessonBlocks, lessonLength } from '../src/index.ts'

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
