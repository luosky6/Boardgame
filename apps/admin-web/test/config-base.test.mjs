// S28e-AC-02：设置的版本随读取记下、保存时带回，别的接口和工作台卡片不受影响。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { CONFIG_BASE, createConfigBase } from '../src/config-base.ts'

const U = 'http://t/api/v1/txn/settings'
const res = (base, status = 200) => new Response('{}', { status, headers: base ? { [CONFIG_BASE]: base } : {} })
const put = (url = U, headers = {}) => new Request(url, { method: 'PUT', body: '{}', headers })

test('读取后保存带上同一接口的版本；保存成功后换成新版本', () => {
  const c = createConfigBase()
  c.onResponse(new Request(`${U}?x=1`), res('txn.settings=s3'))
  const a = put()
  c.onRequest(a)
  assert.equal(a.headers.get(CONFIG_BASE), 'txn.settings=s3')
  c.onResponse(a, res('txn.settings=s4'))
  const b = put()
  c.onRequest(b)
  assert.equal(b.headers.get(CONFIG_BASE), 'txn.settings=s4')
})

test('保存被拒绝后版本不变，再点保存仍会被拒绝', () => {
  const c = createConfigBase()
  c.onResponse(new Request(U), res('txn.settings=s3'))
  c.onResponse(put(), res('txn.settings=s9', 409))
  const a = put()
  c.onRequest(a)
  assert.equal(a.headers.get(CONFIG_BASE), 'txn.settings=s3')
})

test('没读过的接口不带；已经带了（工作台卡片的空值）不覆盖；读取请求不带', () => {
  const c = createConfigBase()
  c.onResponse(new Request(U), res('txn.settings=s3'))
  const other = put('http://t/api/v1/ops/settings')
  c.onRequest(other)
  assert.equal(other.headers.get(CONFIG_BASE), null)
  const card = put(U, { [CONFIG_BASE]: '' })
  c.onRequest(card)
  assert.equal(card.headers.get(CONFIG_BASE), '')
  const get = new Request(U)
  c.onRequest(get)
  assert.equal(get.headers.get(CONFIG_BASE), null)
})
