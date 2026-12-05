// 完整环境（make up + 种子数据）的冒烟测试。
// S1-AC-01：顾客端、店员端、后台都能打开并显示后端健康状态（S2 起需要先登录）。
// S2：模拟登录、后台扫码登录、桌位标签链接（/t/<令牌>）打开 C-05，更换后旧标签失效（S2-AC-08）。
// S3：C-02 筛选后打开 C-03；盒子标签链接（/g/<令牌>）打开桌游详情（S3-AC-11）。
// 用法：BASE_URL=http://localhost:8080 pnpm --filter @boardgame/smoke smoke
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright'

const BASE = process.env.BASE_URL ?? 'http://localhost:8080'
const TIMEOUT = { timeout: 15_000 }
let browser

before(async () => {
  browser = await chromium.launch()
})
after(async () => {
  await browser?.close()
})

/** 每个用例用独立的浏览器上下文（独立的本地存储，即独立的登录状态），并收集页面错误 */
async function newPage() {
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  return { page, errors, close: () => ctx.close() }
}

/** 小程序 H5 的模拟登录：点"微信登录"，在弹出的列表里选演示身份 */
async function miniappLogin(page, label) {
  await page.goto(`${BASE}/m/`)
  await page.getByText('微信登录').first().click(TIMEOUT)
  await page.getByText(label).first().click(TIMEOUT)
}

async function api(path, { method = 'GET', token, body } = {}) {
  const headers = { 'Content-Type': 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  if (method !== 'GET') headers['Idempotency-Key'] = randomUUID()
  const res = await fetch(BASE + path, { method, headers, body: body && JSON.stringify(body) })
  return { status: res.status, data: res.status === 204 ? null : await res.json() }
}

test('后端健康检查', async () => {
  for (const path of ['/health', '/ready']) {
    const res = await fetch(BASE + path)
    assert.equal(res.status, 200, path)
  }
})

test('顾客端 H5：未登录进入登录页，模拟登录后到首页并显示后端健康状态', async () => {
  const { page, errors, close } = await newPage()
  await miniappLogin(page, '演示顾客')
  await page.getByText('C-01 首页').first().waitFor(TIMEOUT)
  await page.getByText('后端状态：正常').first().waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
  await close()
})

test('店员端 H5：店员登录后默认进入桌况，能看到桌位列表', async () => {
  const { page, errors, close } = await newPage()
  await miniappLogin(page, '演示店员')
  await page.getByText('T001').first().waitFor(TIMEOUT)
  await page.getByText('演示店员 · 店员').first().waitFor(TIMEOUT)
  assert.match(page.url(), /staff\/S01Tables/)
  assert.deepEqual(errors, [])
  await close()
})

test('后台：扫码登录页 → 模拟扫码确认 → 进入后台并显示后端健康状态', async () => {
  const { page, errors, close } = await newPage()
  await page.goto(`${BASE}/admin/`)
  await page.getByText('扫码登录').first().waitFor(TIMEOUT)
  await page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await page.getByText('M-01 店铺状况').first().waitFor(TIMEOUT)
  await page.getByText('后端：正常').first().waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
  await close()
})

test('桌位标签：/t/<令牌> 打开 C-05；更换标签后旧链接提示失效', async () => {
  const login = await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })
  assert.equal(login.status, 200)
  const token = login.data.token
  const tables = await api('/api/v1/str/tables', { token })
  const t1 = tables.data.find((t) => t.code === 'T001')
  const issue = () => api(`/api/v1/str/tables/${t1.id}/tags`, { method: 'POST', token, body: { kind: 'QR' } })
  const first = (await issue()).data
  const second = (await issue()).data
  const path = (url) => new URL(url).pathname // 标签链接的域名来自 PUBLIC_BASE_URL，这里统一换成 BASE

  const { page, errors, close } = await newPage()
  await page.goto(BASE + path(second.url))
  await page.getByText('T001').first().waitFor(TIMEOUT)
  await page.getByText('请联系店员开台').first().waitFor(TIMEOUT)
  await page.goto(BASE + path(first.url))
  await page.reload() // hash 路由：同一页面只换参数时需要重新加载
  await page.getByText('标签已失效，请联系店员').first().waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
  await close()
})

test('桌游库：C-02 按人数筛选后打开 C-03 详情', async () => {
  const { page, errors, close } = await newPage()
  await page.goto(`${BASE}/m/#/customer/C02Games/index`)
  await page.getByText('盒可用').first().waitFor(TIMEOUT)
  await page.getByText('筛选').first().click(TIMEOUT)
  await page.getByText('4人', { exact: true }).first().click(TIMEOUT)
  const first = page.locator('.game-item').first()
  await first.waitFor(TIMEOUT)
  await first.click()
  await page.getByText('基础信息').first().waitFor(TIMEOUT)
  await page.getByText(/盒可用|暂无可用/).last().waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
  await close()
})

test('盒子标签：/g/<令牌> 打开桌游详情（未登录的顾客）', async () => {
  const login = await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })
  const token = login.data.token
  const copies = await api('/api/v1/gam/copies?limit=1', { token })
  assert.equal(copies.status, 200)
  const copy = copies.data[0]
  const tag = await api(`/api/v1/gam/copies/${copy.id}/tags`, { method: 'POST', token, body: { kind: 'NFC' } })
  assert.equal(tag.status, 201)

  const { page, errors, close } = await newPage()
  await page.goto(BASE + new URL(tag.data.url).pathname)
  await page.getByText(`你拿着的是 ${copy.code}`).first().waitFor(TIMEOUT)
  await page.getByText('基础信息').first().waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
  await close()
})
