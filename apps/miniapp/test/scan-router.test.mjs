// S2：扫码路由只把码值解析成"要打开的页面"，不触发操作（硬性规则 7）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseScan } from '../src/services/scanRouter.ts'

const TOKEN = 'Ab3_dE-9xYzQ1234'

test('桌位链接：任意域名、可带结尾斜杠和查询串', () => {
  for (const url of [
    `http://localhost:8080/t/${TOKEN}`,
    `https://store.example.com/t/${TOKEN}/`,
    `https://store.example.com/t/${TOKEN}?from=nfc`,
    `/t/${TOKEN}`
  ]) {
    assert.deepEqual(parseScan(url), { kind: 'table', token: TOKEN })
  }
})

test('前缀码：后台登录、邀请、身份码保留原文交给后端校验', () => {
  assert.deepEqual(parseScan(' bg:login:abc '), { kind: 'adminLogin', text: 'bg:login:abc' })
  assert.deepEqual(parseScan('bg:invite:xyz'), { kind: 'invite', text: 'bg:invite:xyz' })
  assert.deepEqual(parseScan('bg:id:tok'), { kind: 'identity', text: 'bg:id:tok' })
})

test('无法识别：桌号明文、其他路径、非法令牌', () => {
  for (const v of ['T001', 'https://x.com/g/abc12345', 'https://x.com/t/短', 'https://x.com/t/a/b', '']) {
    assert.equal(parseScan(v).kind, 'unknown')
  }
})
