// S27d 店长工作台的纯逻辑：SSE 解析、很小的 markdown、条目分组。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { groupTurns, mergeEntries, microYuan, parseMd, parseSse, sessionGroup } from '../src/pages/agent/model.ts'

test('SSE：完整事件解析出来，不完整的留到下次，心跳忽略', () => {
  const { events, rest } = parseSse('data: {"type":"delta","text":"你"}\n\n: ping\n\ndata: {"type":"do')
  assert.deepEqual(events, [{ type: 'delta', text: '你' }])
  assert.equal(rest, 'data: {"type":"do')
  const next = parseSse(rest + 'ne"}\n\n')
  assert.deepEqual(next.events, [{ type: 'done' }])
  assert.equal(next.rest, '')
})

test('markdown：段落、加粗、列表、表格；不认 HTML', () => {
  const blocks = parseMd('本周收入 **¥1,234.00**。\n\n- 第一\n- 第二\n\n| 渠道 | 新用户 |\n|---|---:|\n| 点评 | 14 |\n| <b>x</b> | 1 |')
  assert.equal(blocks.length, 3)
  assert.deepEqual(blocks[0], {
    kind: 'p',
    parts: [
      { text: '本周收入 ', bold: false },
      { text: '¥1,234.00', bold: true },
      { text: '。', bold: false }
    ]
  })
  assert.equal(blocks[1].kind, 'ul')
  assert.equal(blocks[1].items.length, 2)
  assert.equal(blocks[2].kind, 'table')
  assert.deepEqual(blocks[2].head.map((c) => c[0].text), ['渠道', '新用户'])
  assert.equal(blocks[2].rows[1][0][0].text, '<b>x</b>') // 原样当文字
})

test('条目按轮分组、按序号合并去重', () => {
  const e = (seq, turn, kind) => ({ seq, turn_id: turn, kind, data: {}, created_at: '' })
  const all = mergeEntries([e(1, 'a', 'ASK'), e(2, 'a', 'STEP')], [e(2, 'a', 'STEP'), e(4, 'b', 'ANSWER'), e(3, 'b', 'ASK')])
  assert.deepEqual(all.map((x) => x.seq), [1, 2, 3, 4])
  assert.deepEqual(groupTurns(all).map((g) => g.entries.length), [2, 2])
})

test('会话按门店日期分组；费用显示', () => {
  const now = new Date('2026-12-22T15:00:00Z') // 上海 23:00
  assert.equal(sessionGroup('2026-12-22T00:30:00Z', now), 'today')
  assert.equal(sessionGroup('2026-12-21T16:30:00Z', now), 'today') // 上海 12-22 00:30
  assert.equal(sessionGroup('2026-12-21T15:30:00Z', now), 'week') // 上海 12-21 23:30
  assert.equal(sessionGroup('2026-12-18T02:00:00Z', now), 'week')
  assert.equal(sessionGroup('2026-12-01T02:00:00Z', now), 'older')
  assert.equal(microYuan(20_000), '¥0.020')
  assert.equal(microYuan(420_000_000), '¥420.00')
})
