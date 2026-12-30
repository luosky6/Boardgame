// 完整环境（make up + 种子数据）的冒烟测试。
// S1-AC-01：顾客端、店员端、后台都能打开并显示后端健康状态（S2 起需要先登录）。
// S2：模拟登录、后台扫码登录、桌位标签链接（/t/<令牌>）打开 C-05，更换后旧标签失效（S2-AC-08）。
// S13a：渠道链接 /c/<编号>、渠道报表、M-02 运营与渠道分页。
// S13b：自动化规则、手动刷新分群、M-07 分群与自动化分页。
// S13c：顾客 C-18 我的对局；店员 S-16 配件检查完成；后台 M-06 配件检查设置。
// S13d：天气导入、校历、M-02 外部因素与 M-06 校历分页。
// S3：C-02 筛选后打开 C-03；盒子标签链接（/g/<令牌>）打开桌游详情（S3-AC-11）。
// S4：店员 +1 登记 → 顾客扫桌位码按编号绑定 → 店员换桌（点选兜底；拖动命中有单元测试）→ 移除 → 桌位释放。
// S5a：店员结账 → 登记线下收款付清 → 玩家结束、桌位释放；店员出示订单码 → 顾客 /p/<支付码> 模拟微信支付 → 付清。
// S37：收款、入桌的请求到达后端但响应丢失 → 确认结果，不重复登记。
// S38：打折、部分退款、代点单、积分兑换、后台调整储值同样如此。
// S5b：C-12 充值 → 模拟微信支付 → 余额到账；顾客在 C-07 用储值支付结账单 → 付清、桌位释放。
// S5c：顾客 C-09 点饮料挂到结账 → 店员结账含该行 → 线下收款 → 店长部分退款（API）。
// S5d：后台 M-08 收入日报与对账分页可打开；API 现金对账得到比对结果；顾客 C-13 看到自己的账单。
// S10a：后台 M-06 自动优惠、优惠券分页；店长发券 → 顾客 C-07 选券 → 付清 → C-16 已使用。
// S10b：C-01 地图；C-03 加入想玩 → C-04；后台 M-04 地图编辑器、M-12 导出、M-13 系统状态。
// 用法：BASE_URL=http://localhost:8080 pnpm --filter @boardgame/smoke smoke
// 自签证书的 HTTPS 演练（S11）：再加 SMOKE_IGNORE_HTTPS_ERRORS=1（只在演练时用）
// 站点密码（S11 spec §9.2）：SMOKE_SITE_PASSWORD（用户 SMOKE_SITE_USER，默认 boardgame）
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright'

const BASE = process.env.BASE_URL ?? 'http://localhost:8080'
const IGNORE_HTTPS_ERRORS = process.env.SMOKE_IGNORE_HTTPS_ERRORS === '1'
if (IGNORE_HTTPS_ERRORS) process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0' // 接口调用（fetch）也接受自签证书
const SITE_USER = process.env.SMOKE_SITE_USER || 'boardgame'
const SITE_PASSWORD = process.env.SMOKE_SITE_PASSWORD || ''
const SITE_BASIC = 'Basic ' + Buffer.from(`${SITE_USER}:${SITE_PASSWORD}`).toString('base64')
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
  const ctx = await browser.newContext({
    ignoreHTTPSErrors: IGNORE_HTTPS_ERRORS,
    httpCredentials: SITE_PASSWORD ? { username: SITE_USER, password: SITE_PASSWORD } : undefined
  })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  return { page, errors, close: () => ctx.close() }
}

/** 小程序 H5 的模拟登录：点"微信登录"，在弹出的列表里选演示身份 */
async function miniappLogin(page, label) {
  await page.goto(`${BASE}/m/#/customer/C15Login/index`)
  await page.getByText('微信登录').first().click(TIMEOUT)
  await page.getByText(label).first().click(TIMEOUT)
}

/** 站点密码启用时：先用 Basic 打开页面，拿到接口要用的 Cookie（S11 spec §9.2） */
let siteCookie = null
async function siteCookieHeader() {
  if (!SITE_PASSWORD) return null
  if (siteCookie === null) {
    const res = await fetch(`${BASE}/m/`, { headers: { Authorization: SITE_BASIC } })
    assert.equal(res.status, 200, '站点密码不对')
    siteCookie = (res.headers.get('set-cookie') ?? '').split(';')[0]
    assert.ok(siteCookie.startsWith('bg_site='), '站点密码通过后应下发 bg_site')
  }
  return siteCookie
}

async function api(path, { method = 'GET', token, body, extra = {} } = {}) {
  const headers = { 'Content-Type': 'application/json', ...extra }
  const cookie = await siteCookieHeader()
  if (cookie) headers.Cookie = cookie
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

test('站点密码（S11-AC-10）：没有密码打不开页面和接口；健康检查不需要', { skip: !SITE_PASSWORD && '没有设置 SMOKE_SITE_PASSWORD' }, async () => {
  assert.equal((await fetch(`${BASE}/m/`)).status, 401)
  assert.equal((await fetch(`${BASE}/admin/`)).status, 401)
  assert.equal((await fetch(`${BASE}/api/v1/str/store`)).status, 401)
  assert.equal((await fetch(`${BASE}/m/`, { headers: { Authorization: 'Basic eDp5' } })).status, 401)
  // Basic 不能直接用于接口：接口只认页面认证后下发的 Cookie
  assert.equal((await fetch(`${BASE}/api/v1/str/store`, { headers: { Authorization: SITE_BASIC } })).status, 401)
  assert.equal((await fetch(`${BASE}/health`)).status, 200)
  const cookie = await siteCookieHeader()
  assert.equal((await fetch(`${BASE}/api/v1/gam/floor`)).status, 401)
  const res = await fetch(`${BASE}/api/v1/gam/floor`, { headers: { Cookie: cookie } })
  assert.equal(res.status, 200, '带 Cookie 应能到达后端（公开的门店地图）')
})

test('没登录打开首页不跳登录页，能用基础查询，看不到规则问题（S26-AC-01）', async () => {
  const { page, errors, close } = await newPage()
  await page.goto(`${BASE}/m/`)
  await page.locator('.home__status').first().waitFor(TIMEOUT)
  await page.locator('.home__quick .chip', { hasText: '怎么收费' }).click(TIMEOUT)
  await page.getByText('按人、按时长计费').first().waitFor(TIMEOUT)
  await page.locator('.rules__input textarea').fill('现在有空桌吗')
  await page.locator('.rules__send').click(TIMEOUT)
  await page.getByText(/有 \d+ 张空桌|暂时没有空桌/).first().waitFor(TIMEOUT)
  assert.equal(await page.getByText('值得留意').count(), 0)
  assert.deepEqual(errors, [])
  await close()
})

test('顾客端 H5：模拟登录后到首页，底部会员码能弹出动态码（S14a-AC-02）', async () => {
  const { page, errors, close } = await newPage()
  await miniappLogin(page, '演示顾客')
  await page.locator('.home__status').first().waitFor(TIMEOUT)
  await page.locator('.tab-bar__code').click(TIMEOUT)
  await page.getByText(/动态码 · \d+ 秒后自动刷新/).first().waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
  await close()
})

test('布局切换（S14g-AC-01、02）：电脑宽度默认平板电脑布局；演示按钮切到手机窗口，刷新后保持', async () => {
  const { page, errors, close } = await newPage()
  await page.setViewportSize({ width: 1280, height: 800 })
  await miniappLogin(page, '演示顾客')
  await page.locator('.home__status').first().waitFor(TIMEOUT)
  const cls = () => page.evaluate(() => document.documentElement.className)
  assert.match(await cls(), /layout-wide/)
  const sw = page.locator('#layout-switch')
  await sw.click(TIMEOUT) // 自动 → 手机
  assert.match(await cls(), /layout-phone layout-framed/)
  await page.reload()
  await page.locator('.home__status').first().waitFor(TIMEOUT)
  assert.match(await cls(), /layout-framed/)
  assert.match(await sw.textContent(), /手机/)
  await sw.click(TIMEOUT) // 手机 → 平板电脑
  assert.match(await cls(), /layout-wide/)
  assert.deepEqual(errors, [])
  await close()
})

test('店员端 H5：店员登录后默认进入桌况，能看到桌位列表，更多页显示后端健康状态', async () => {
  const { page, errors, close } = await newPage()
  await miniappLogin(page, '演示店员')
  await page.locator('.board-table').first().waitFor(TIMEOUT)
  assert.match(page.url(), /staff\/S01Tables/)
  // S14h-AC-04、05：底部中间扫码按钮；右上角消息铃铛点进消息中心
  await page.locator('.tab-bar__code').filter({ hasText: '扫码' }).waitFor(TIMEOUT)
  await page.locator('.msg-bell').click(TIMEOUT)
  await page.waitForURL(/staff\/S08Messages/, TIMEOUT)
  // 等转场结束（桌况页被盖住）再后退，否则 Taro 会吞掉这次后退
  await page.locator('.board-table:visible').first().waitFor({ state: 'detached', ...TIMEOUT })
  await page.goBack()
  await page.locator('.board-table:visible').first().waitFor(TIMEOUT)
  // "更多"页按定稿不再显示后端状态行；能打开并显示功能宫格即可
  await page.locator('.tab-bar__item').filter({ hasText: '更多' }).click(TIMEOUT)
  await page.getByText('每日检查').first().waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
  await close()
})

test('S50-AC-09 后台：扫码登录页 → 模拟扫码确认 → 进入后台并显示后端健康状态', async (t) => {
  const { page, errors, close } = await newPage()
  await page.goto(`${BASE}/admin/`)
  await page.getByText('扫码登录').first().waitFor(TIMEOUT)
  const initial = await page.evaluate(() => {
    const scripts = performance.getEntriesByType('resource').filter((r) => r.name.includes('.js'))
    return { ms: Math.round(performance.now()), bytes: scripts.reduce((n, r) => n + r.decodedBodySize, 0) }
  })
  assert.ok(initial.bytes > 0)
  t.diagnostic(`后台登录首屏 ${initial.ms} ms，解码后 JS ${Math.round(initial.bytes / 1024)} KiB`)
  await page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await page.getByText('服务正常').first().waitFor(TIMEOUT)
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
  await page.getByText(/还没开台|已开台/).first().waitFor(TIMEOUT)
  await page.goto(BASE + path(first.url))
  await page.reload() // hash 路由：同一页面只换参数时需要重新加载
  await page.getByText('标签已失效，请联系店员').first().waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
  await close()
})

test('桌游库：C-02 首页点「4 人局」进全部桌游（C-19）后打开 C-03 详情', async () => {
  const { page, errors, close } = await newPage()
  await page.goto(`${BASE}/m/#/customer/C02Games/index`)
  await page.getByText('4 人局', { exact: true }).first().click(TIMEOUT)
  // S16：桌游库首页的快捷人数进完整列表；页面栈里藏着的上一页不算（先等进入 C-19，只在 C-19 里找）
  await page.waitForURL(/C19AllGames/, TIMEOUT)
  const first = page.locator('.c19 .game-item:visible').first()
  await first.waitFor(TIMEOUT)
  await first.click(TIMEOUT)
  await page.getByText('在店状态').first().waitFor(TIMEOUT)
  await page.locator('.game-pill').getByText(/可用 \d+ \/ 共 \d+ 盒|暂无可用/).last().waitFor(TIMEOUT)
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
  await page.getByText(/你拿着的这盒 · /).first().waitFor(TIMEOUT)
  await page.getByText('在店状态').first().waitFor(TIMEOUT)
  // 顾客端不显示实体编号（S14c-AC-04）
  assert.equal(await page.getByText(copy.code).count(), 0)
  assert.deepEqual(errors, [])
  await close()
})

test('营业会话：+1 登记 → 顾客按编号绑定 → 换桌 → 移除 → 释放', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.token
  // 重复运行时先清掉演示顾客正在计时的玩家
  const mine = (await api('/api/v1/ses/me/current', { token: cust })).data
  if (mine) {
    const r = await api('/api/v1/ses/seats/remove', {
      method: 'POST',
      token: mgr,
      body: { seat_ids: [mine.seat_id], reason: '冒烟测试清理' }
    })
    assert.equal(r.status, 200)
  }
  const board = (await api('/api/v1/ses/board', { token: mgr })).data
  const free = board.tables.filter((t) => !t.session_id && t.service_status === 'IN_SERVICE')
  assert.ok(free.length >= 2, '至少需要两张空闲桌')
  const [a, b] = free
  const tag = (await api(`/api/v1/str/tables/${a.table_id}/tags`, { method: 'POST', token: mgr, body: { kind: 'QR' } })).data

  // 店员：在 A 桌 +1 登记
  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  const cardA = await staffTable(staff.page, a.table_id)
  await cardA.locator('.board-table__enter, .board-table__plus').first().click(TIMEOUT)
  const seat = cardA.locator('.seat').first()
  await seat.waitFor(TIMEOUT)
  const label = (await seat.innerText()).split('\n')[0].trim()
  assert.match(label, /^[A-Za-z]+\d+-\d{2}$/)

  // 顾客：扫 A 桌码 → 登录 → 选自己的编号"就是我" → 游玩中心
  const cust1 = await newPage()
  await cust1.page.goto(BASE + new URL(tag.url).pathname)
  await cust1.page.getByText('登录并绑定我的计时').click(TIMEOUT)
  await cust1.page.getByText('微信登录').first().click(TIMEOUT)
  await cust1.page.getByText('演示顾客').first().click(TIMEOUT)
  const row = cust1.page.locator('.row', { hasText: label })
  await row.getByText('就是我').click(TIMEOUT)
  await cust1.page.getByText('确定').last().click(TIMEOUT)
  await cust1.page.getByText('结账请到前台').first().waitFor(TIMEOUT)
  await cust1.page.getByText('计时中').first().waitFor(TIMEOUT)
  assert.equal((await api('/api/v1/ses/me/current', { token: cust })).data.table_id, a.table_id)

  // 店员：点玩家 → 菜单里点移到别桌 → 点 B 桌 → 确认；A 桌释放
  await staff.page.reload()
  await cardA.locator('.seat').first().click(TIMEOUT)
  await staff.page.getByText('移到别桌', { exact: true }).click(TIMEOUT)
  const cardB = await staffTable(staff.page, b.table_id)
  await cardB.locator('.board-table__code').click(TIMEOUT)
  await staff.page.getByText('确定').last().click(TIMEOUT)
  await cardB.locator('.seat').first().waitFor(TIMEOUT)
  await (await staffTable(staff.page, a.table_id)).getByText('空闲').waitFor(TIMEOUT)
  const moved = (await api('/api/v1/ses/me/current', { token: cust })).data
  assert.equal(moved.table_id, b.table_id)
  assert.equal(moved.label, label) // 换桌后编号不变

  // 店员：点 B 桌 → 桌位卡"详情"进 S-03 → 选中 → 移除（填原因）→ 本桌释放（S14d-AC-02）
  await cardB.locator('.board-table__code').click()
  await staff.page.getByText('详情', { exact: true }).click(TIMEOUT)
  await staff.page.getByText(label).first().click(TIMEOUT)
  await staff.page.getByText('移除', { exact: true }).click(TIMEOUT)
  await staff.page.locator('input[placeholder="原因（必填）"]').fill('冒烟测试')
  await staff.page.getByText('确认', { exact: true }).click(TIMEOUT)
  await staff.page.getByText(/本桌已释放/).first().waitFor(TIMEOUT)
  assert.equal((await api('/api/v1/ses/me/current', { token: cust })).data, null)

  assert.deepEqual([...staff.errors, ...cust1.errors], [])
  await staff.close()
  await cust1.close()
})

/** S-01 平面图只画当前楼层：找不到这张桌就依次切楼层（S14d） */
async function staffTable(page, tableId) {
  const loc = page.locator(`#tb-${tableId}`)
  await page.locator('.board-table').first().waitFor(TIMEOUT)
  if (await loc.count()) return loc
  for (const f of await page.locator('.s01__floors .seg__item').all()) {
    await f.click()
    if (await loc.count()) return loc
  }
  return loc
}

/** 等到某张桌被释放（付清后由事件订阅者异步关闭玩家） */
async function waitReleased(mgr, tableId) {
  for (let i = 0; i < 30; i++) {
    const board = (await api('/api/v1/ses/board', { token: mgr })).data
    if (!board.tables.find((t) => t.table_id === tableId).session_id) return
    await new Promise((r) => setTimeout(r, 500))
  }
  assert.fail('付清后桌位没有释放')
}

async function freeTable(mgr) {
  const board = (await api('/api/v1/ses/board', { token: mgr })).data
  const free = board.tables.find((t) => !t.session_id && t.service_status === 'IN_SERVICE')
  assert.ok(free, '需要一张空闲桌')
  return free
}

test('结账：选中玩家结账 → 登记线下收款付清 → 桌位释放', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const t = await freeTable(mgr)
  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  const card = await staffTable(staff.page, t.table_id)
  await card.locator('.board-table__enter, .board-table__plus').first().click(TIMEOUT)
  await card.locator('.seat').first().click(TIMEOUT)
  // 点玩家直接打开操作菜单
  await staff.page.locator('.seat-menu').getByText('已选 1 位', { exact: false }).waitFor(TIMEOUT)
  await staff.page.getByText('结账（1 位）').click(TIMEOUT)
  await staff.page.getByText(/报价保留/).first().waitFor(TIMEOUT)
  await staff.page.getByText('登记线下收款').click(TIMEOUT)
  await staff.page.getByText('确认收款').click(TIMEOUT) // 金额默认为未付金额
  await staff.page.getByText('已付清').first().waitFor(TIMEOUT)
  await waitReleased(mgr, t.table_id)
  assert.deepEqual(staff.errors, [])
  await staff.close()
})

/** 第一次匹配的写请求照常到达后端并执行，页面收不到响应；reached=false 时请求根本没发出去 */
async function loseFirst(page, pattern, reached = true) {
  let n = 0
  await page.route(pattern, async (route) => {
    if (route.request().method() !== 'POST' || n++ > 0) return route.continue()
    if (reached) assert.ok((await route.fetch()).ok(), '第一次请求应当在后端成功')
    await route.abort('connectionreset')
  })
  return () => n
}

/** 登录信息读到之前按钮是禁用的，等它可用 */
const registerButton = (page) => page.locator('taro-button-core:not([disabled]):visible', { hasText: '确认登记，开始计时' })

/** S50-AC-03 已开桌从 1 人起选。明确选到原场景要追加的人数，仍检查完整的登记结果。 */
async function chooseAdditionalPlayers(page, n) {
  const value = page.locator('.s02:visible .stepper__value')
  await value.waitFor(TIMEOUT)
  assert.equal(await value.innerText(), '1')
  for (let i = 1; i < n; i++) await page.locator('.s02:visible .stepper__btn--plus').click(TIMEOUT)
  assert.equal(await value.innerText(), String(n))
}

test('响应丢失（S37-AC-02、04、05）：登记 4 人没收到结果，重新打开页面后确认结果仍是 4 人', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const t = await freeTable(mgr)
  const seats = async () => (await api('/api/v1/ses/board', { token: mgr })).data.tables.find((x) => x.table_id === t.table_id).seats
  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  await staff.page.locator('.board-table').first().waitFor(TIMEOUT)
  const sent = await loseFirst(staff.page, `**/ses/tables/${t.table_id}/players`)
  await staff.page.goto(`${BASE}/m/#/staff/S02Register/index?table_id=${t.table_id}&code=${t.code}&capacity=4`)
  await registerButton(staff.page).click(TIMEOUT)
  await staff.page.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  assert.equal((await seats()).length, 4)
  await staff.page.reload()
  await staff.page.getByText('确认结果', { exact: true }).click(TIMEOUT)
  // 地址先变、页面后显示；没等显示就改地址，后到的页面会盖住新页面
  await staff.page.getByText('本桌桌游').waitFor(TIMEOUT)
  assert.match(staff.page.url(), /staff\/S03Session/)
  assert.equal((await seats()).length, 4, '重试不能多加人')
  assert.equal(sent(), 2)
  // 有了明确结果，再登记一批就是新的
  await staff.page.goto(`${BASE}/m/#/staff/S02Register/index?table_id=${t.table_id}&code=${t.code}&capacity=4`)
  await chooseAdditionalPlayers(staff.page, 4)
  await registerButton(staff.page).click(TIMEOUT)
  for (let i = 0; i < 20 && (await seats()).length < 8; i++) await new Promise((r) => setTimeout(r, 250))
  const all = await seats()
  assert.equal(all.length, 8)
  await api('/api/v1/ses/seats/remove', { method: 'POST', token: mgr, body: { seat_ids: all.map((s) => s.id), reason: '冒烟测试' } })
  assert.deepEqual(staff.errors, [])
  await staff.close()
})

test('响应丢失（S37-AC-09）：快捷加人后到登记页处理；读不到后台不清除；换店员看不到；不再登记后可重新登记', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const t = await freeTable(mgr)
  const seats = async () => (await api('/api/v1/ses/board', { token: mgr })).data.tables.find((x) => x.table_id === t.table_id).seats
  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  const plus = (await staffTable(staff.page, t.table_id)).locator('.board-table__enter, .board-table__plus').first()
  await loseFirst(staff.page, `**/ses/tables/${t.table_id}/players`)
  await plus.click(TIMEOUT)
  await staff.page.getByText('没有收到结果，再点一次加人去确认').waitFor(TIMEOUT)
  await plus.click(TIMEOUT)
  const drop = staff.page.getByText('不再提交', { exact: true }).first()
  await drop.waitFor(TIMEOUT)
  assert.equal((await seats()).length, 1)

  // 同一台设备换店长登录：看不到店员的提示
  const url = staff.page.url()
  const as = async (token) => {
    await staff.page.evaluate((v) => localStorage.setItem('session.token', JSON.stringify({ data: v })), token)
    await staff.page.goto(url)
    await staff.page.reload()
  }
  const mine = await staff.page.evaluate(() => JSON.parse(localStorage.getItem('session.token')).data)
  await as(mgr)
  await staff.page.locator('text=确认登记，开始计时 >> visible=true').waitFor(TIMEOUT)
  assert.equal(await drop.count(), 0)
  await as(mine)

  // S52-AC-02：收款核销页列出这次登记，点开回到登记页；换店长登录看不到
  const list = `${BASE}/m/#/staff/S07Checkout/index`
  const row = staff.page.locator('.list__row:visible', { hasText: '去核对' })
  for (const token of [mgr, mine]) {
    await staff.page.evaluate((v) => localStorage.setItem('session.token', JSON.stringify({ data: v })), token)
    await staff.page.goto(list)
    await staff.page.reload()
    await staff.page.getByText('进行中的结账', { exact: true }).waitFor(TIMEOUT)
    if (token === mgr) assert.equal(await row.count(), 0)
  }
  await row.filter({ hasText: '登记 1 位' }).filter({ hasText: t.code }).click(TIMEOUT)
  await drop.waitFor(TIMEOUT)

  // 读不到后台：提示还在
  await staff.page.route('**/ses/board', (route) => route.abort())
  await drop.click(TIMEOUT)
  await staff.page.getByText('网络不可用，请稍后重试').waitFor(TIMEOUT)
  assert.equal(await staff.page.getByText(/这桌现在有/).count(), 0)
  await staff.page.unroute('**/ses/board')

  await drop.click(TIMEOUT)
  await staff.page.getByText(/这桌现在有 1 位玩家/).waitFor(TIMEOUT)
  await staff.page.getByText('确定', { exact: true }).last().click(TIMEOUT)
  await registerButton(staff.page).waitFor(TIMEOUT)
  assert.equal((await seats()).length, 1)
  await chooseAdditionalPlayers(staff.page, Math.min(t.capacity, 4))
  await registerButton(staff.page).click(TIMEOUT)
  await staff.page.waitForURL(/staff\/S03Session/, TIMEOUT)
  const all = await seats()
  assert.equal(all.length, 1 + Math.min(t.capacity, 4))
  await api('/api/v1/ses/seats/remove', { method: 'POST', token: mgr, body: { seat_ids: all.map((s) => s.id), reason: '冒烟测试' } })
  assert.deepEqual(staff.errors, [])
  await staff.close()
})

for (const reached of [true, false]) {
  test(`响应丢失（S37-AC-01、03、05）：登记部分现金，${reached ? '后端已提交' : '请求没到后端'}，确认结果后只有一笔`, async () => {
    const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
    const t = await freeTable(mgr)
    const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 3, identity_codes: [] } })
    const co = await api('/api/v1/ses/checkouts', { method: 'POST', token: mgr, body: { seat_ids: reg.data.seats.map((s) => s.id), end_overrides: [] } })
    const id = co.data.order.id
    const paid = async () => (await api(`/api/v1/txn/orders/${id}`, { token: mgr })).data.payments.map((p) => p.amount_fen)
    const staff = await newPage()
    await miniappLogin(staff.page, '演示店员')
    await staff.page.locator('.board-table').first().waitFor(TIMEOUT)
    await loseFirst(staff.page, `**/txn/orders/${id}/offline-payments`, reached)
    await staff.page.goto(`${BASE}/m/#/staff/S07Checkout/index?id=${co.data.id}`)
    const pay = async () => {
      await staff.page.getByText('登记线下收款').click(TIMEOUT)
      await staff.page.locator('input[type="number"], input[inputmode="decimal"], .field input').last().fill('1')
      await staff.page.getByText('确认收款', { exact: true }).click(TIMEOUT)
    }
    await pay()
    await staff.page.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
    assert.equal(await staff.page.getByText('登记线下收款').count(), 0, '处理完之前不能再收款')
    assert.deepEqual(await paid(), reached ? [100] : [])
    // S52-AC-01、03：离开后在桌况页有提示，收款核销页列出这一条；订单读不出来也能点开
    await staff.page.goto(`${BASE}/m/#/staff/S01Tables/index`)
    await staff.page.getByText(/有 1 项操作没有收到结果/).click(TIMEOUT)
    const row = staff.page.locator('.list__row:visible', { hasText: '去核对' })
    await row.filter({ hasText: '现金 ¥1.00' }).filter({ hasText: co.data.order.code }).waitFor(TIMEOUT)
    await staff.page.route(`**/txn/orders/${id}`, (r) => r.abort())
    await staff.page.reload()
    await row.filter({ hasText: '现金 ¥1.00' }).waitFor(TIMEOUT)
    assert.equal(await row.filter({ hasText: co.data.order.code }).count(), 0)
    await staff.page.unroute(`**/txn/orders/${id}`)
    // 登录信息也读不出来（还在断网）时，提示和列表都不能消失
    await staff.page.route('**/iam/auth/session', (r) => r.abort())
    const tab = (name) => staff.page.locator('.tab-bar__text:visible', { hasText: name })
    await tab('桌况').click(TIMEOUT)
    await staff.page.getByText(/有 1 项操作没有收到结果/).filter({ visible: true }).click(TIMEOUT)
    await row.filter({ hasText: '现金 ¥1.00' }).waitFor(TIMEOUT)
    await staff.page.unroute('**/iam/auth/session')
    await row.click(TIMEOUT)
    await staff.page.getByText('确认结果', { exact: true }).filter({ visible: true }).waitFor(TIMEOUT)
    await staff.page.getByText('确认结果', { exact: true }).click(TIMEOUT)
    await staff.page.getByText('登记线下收款').waitFor(TIMEOUT)
    assert.deepEqual(await paid(), [100])
    await staff.page.goto(`${BASE}/m/#/staff/S01Tables/index`)
    await staff.page.locator('.s01__stats:visible').waitFor(TIMEOUT)
    assert.equal(await staff.page.getByText(/操作没有收到结果/).filter({ visible: true }).count(), 0)
    await staff.page.getByText('收款核销', { exact: true }).filter({ visible: true }).last().click(TIMEOUT)
    await staff.page.locator('.list__row:visible', { hasText: co.data.order.code }).click(TIMEOUT)
    // 再收一笔相同金额是新的一笔
    await pay()
    await staff.page.getByText('登记线下收款').waitFor(TIMEOUT)
    assert.deepEqual(await paid(), [100, 100])
    await api(`/api/v1/txn/orders/${id}/offline-payments`, {
      method: 'POST',
      token: mgr,
      body: { channel: 'CASH', amount_fen: (await api(`/api/v1/txn/orders/${id}`, { token: mgr })).data.due_fen }
    })
    await waitReleased(mgr, t.table_id)
    assert.deepEqual(staff.errors, [])
    await staff.close()
  })
}

/** 点“确认结果”，等提示消失（有了明确结果才会消失） */
async function confirmResult(page) {
  const btn = page.getByText('确认结果', { exact: true }).first()
  await btn.click(TIMEOUT)
  await btn.waitFor({ state: 'hidden', ...TIMEOUT })
}

/** 订单有未确认的操作时，别的入口都不显示 */
async function onlyConfirm(page) {
  for (const entry of ['出示订单码', '扫会员码扣储值', '登记线下收款', '核销团购券', '改价', '退款']) {
    // 关掉的确认框还留在页面里，标题也叫“退款”，不算入口
    const found = await page.getByText(entry, { exact: true }).evaluateAll((els) => els.filter((e) => !e.closest('.taro__modal')).map((e) => e.outerHTML))
    assert.deepEqual(found, [], `没确认之前不能${entry}`)
  }
}

/** 小程序 H5 的确认框：点确定 */
const modalOk = (page) => page.locator('.taro-modal__foot > :last-child').last().click(TIMEOUT)

/** 点“不再提交”，核对后台现在的情况后确定 */
async function giveUp(page, now) {
  await page.getByText('不再提交', { exact: true }).first().click(TIMEOUT)
  await page.getByText(now).waitFor(TIMEOUT)
  await modalOk(page)
  await page.getByText('确认结果', { exact: true }).first().waitFor({ state: 'hidden', ...TIMEOUT })
}

test('响应丢失（S38-AC-01、02、07、08）：打折、部分退款，确认结果后都只有一次', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const t = await freeTable(mgr)
  const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 1, identity_codes: [] } })
  const co = await api('/api/v1/ses/checkouts', { method: 'POST', token: mgr, body: { seat_ids: reg.data.seats.map((s) => s.id), end_overrides: [] } })
  const id = co.data.order.id
  const order = async () => (await api(`/api/v1/txn/orders/${id}`, { token: mgr })).data
  const { page, errors, close } = await newPage()
  await miniappLogin(page, '演示店长')
  await page.waitForURL((u) => !u.href.includes('C15Login'), TIMEOUT)
  // 登录后的路由先变化，桌况还在挂载。等看到刚登记的桌位再打开订单。
  await (await staffTable(page, t.table_id)).locator('.seat').first().waitFor(TIMEOUT)
  await page.goto(`${BASE}/m/#/staff/S07Checkout/index?order=${id}`)

  const discount = async () => {
    await page.getByText('改价', { exact: true }).click(TIMEOUT)
    await page.locator('input[placeholder^="折扣"]').fill('90')
    await page.locator('input[placeholder^="原因"]').fill('冒烟测试')
    await page.getByText('确认', { exact: true }).click(TIMEOUT)
    await page.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  }
  // 没到后端：放弃后可以重新打折
  await loseFirst(page, `**/txn/orders/${id}/adjust`, false)
  await discount()
  await giveUp(page, /后台现在的记录：合计 .+不再提交“打折 90%”/)
  await page.unroute(`**/txn/orders/${id}/adjust`)
  const adjusts = await loseFirst(page, `**/txn/orders/${id}/adjust`)
  await discount()
  await onlyConfirm(page)
  await confirmResult(page)
  assert.equal(adjusts(), 2)
  assert.equal((await order()).lines.filter((l) => l.kind === 'ADJUSTMENT').length, 1, '只能打一次折')

  const paid = await api(`/api/v1/txn/orders/${id}/offline-payments`, { method: 'POST', token: mgr, body: { channel: 'CASH', amount_fen: (await order()).due_fen } })
  assert.equal(paid.data.status, 'PAID')
  await waitReleased(mgr, t.table_id)
  await page.reload()
  const refunds = await loseFirst(page, `**/txn/orders/${id}/refunds`)
  await page.getByText('退款', { exact: true }).last().click(TIMEOUT)
  await page.locator('input[placeholder^="退款金额"]').fill('1')
  await page.locator('input[placeholder^="原因"]').fill('冒烟测试')
  await page.getByText('确认退款', { exact: true }).click(TIMEOUT)
  await modalOk(page)
  await page.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  await onlyConfirm(page)
  await confirmResult(page)
  assert.equal(refunds(), 2)
  assert.deepEqual((await order()).refunds.map((r) => r.amount_fen), [100], '只能退一次')
  assert.deepEqual(errors, [])
  await close()
})

test('响应丢失（S38-AC-03、08）：代点单确认结果后只记一份；不再提交后可以重新点', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const t = await freeTable(mgr)
  const seat = (await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 1, identity_codes: [] } })).data.seats[0]
  const charges = async () => (await api(`/api/v1/ses/seats/${seat.id}/charges`, { token: mgr })).data.map((c) => c.qty)
  const { page, errors, close } = await newPage()
  await miniappLogin(page, '演示店员')
  await page.locator('.board-table').first().waitFor(TIMEOUT)
  await page.goto(`${BASE}/m/#/staff/S10Order/index?seat=${seat.id}&label=x`)
  const submit = () => page.locator('taro-button-core.picker-submit:not([disabled])').click(TIMEOUT)
  const place = async () => {
    await page.locator('.qty__btn--plus').first().click(TIMEOUT)
    await submit()
  }
  await loseFirst(page, '**/ses/product-orders')
  await place()
  await page.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  // S52-AC-02：收款核销页列出这次点单，写明桌号，点开回到代点单
  await page.goto(`${BASE}/m/#/staff/S07Checkout/index`)
  await page.reload()
  await page.locator('.list__row:visible', { hasText: '去核对' }).filter({ hasText: '×1' }).filter({ hasText: t.code }).click(TIMEOUT)
  await page.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  await confirmResult(page)
  assert.deepEqual(await charges(), [1])

  // 第二次没到后端：读不到后台时提示不清除，读到以后才能放弃
  await page.unroute('**/ses/product-orders')
  await loseFirst(page, '**/ses/product-orders', false)
  await place()
  const drop = page.getByText('不再提交', { exact: true }).first()
  await drop.waitFor(TIMEOUT)
  await page.route('**/charges', (route) => route.abort())
  await drop.click(TIMEOUT)
  await page.getByText('网络不可用，请稍后重试').first().waitFor(TIMEOUT)
  assert.equal(await page.locator('.taro-modal__foot:visible').count(), 0)
  await page.unroute('**/charges')
  await drop.click(TIMEOUT)
  await page.getByText(/后台现在还没结账的点单：.+ ×1。/).waitFor(TIMEOUT)
  await modalOk(page)
  await submit() // 放弃后选好的商品还在
  for (let i = 0; i < 20 && (await charges()).length < 2; i++) await new Promise((r) => setTimeout(r, 250))
  assert.deepEqual(await charges(), [1, 1])
  await api('/api/v1/ses/seats/write-off', { method: 'POST', token: mgr, body: { seat_ids: [seat.id], reason: '冒烟测试' } })
  assert.deepEqual(errors, [])
  await close()
})

test('响应丢失（S38-AC-04、08）：积分兑换，确认结果后只扣一次；不再提交后可以重新兑换', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const me = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data
  const product = (await api('/api/v1/txn/catalog', { token: mgr })).data.categories.flatMap((c) => c.products)[0]
  const before = (await api('/api/v1/mbr/points/settings', { token: mgr })).data
  await api('/api/v1/mbr/points/settings', { method: 'PUT', token: mgr, body: { ...before, enabled: true } })
  const name = `冒烟兑换 ${Date.now().toString(36)}`
  const reward = { name, cost: 5, kind: 'PRODUCT', product_id: product.id }
  const made = await api('/api/v1/mbr/points/rewards', { method: 'POST', token: mgr, body: reward })
  assert.ok(made.status < 300, JSON.stringify(made.data))
  await api(`/api/v1/mbr/users/${me.user.id}/points/adjust`, { method: 'POST', token: mgr, body: { delta: 100, reason: '冒烟测试' } })
  const mine = async () => (await api('/api/v1/mbr/me/points/redemptions', { token: me.token })).data.filter((r) => r.name === name)
  const { page, errors, close } = await newPage()
  await miniappLogin(page, '演示顾客')
  await page.locator('.home__status').first().waitFor(TIMEOUT)
  await page.goto(`${BASE}/m/#/customer/C21Points/index`)
  const redeem = async () => {
    await page.locator('.card.row', { hasText: name }).getByText('兑换', { exact: true }).click(TIMEOUT)
    await modalOk(page)
    await page.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  }
  await loseFirst(page, '**/points/redeem', false)
  await redeem()
  await giveUp(page, /有 0 条兑换记录/)
  await page.unroute('**/points/redeem')
  const sent = await loseFirst(page, '**/points/redeem')
  await redeem()
  await confirmResult(page)
  assert.equal(sent(), 2)
  assert.equal((await mine()).length, 1, '只能有一张兑换单')
  await api(`/api/v1/mbr/me/points/redemptions/${(await mine())[0].id}/cancel`, { method: 'POST', token: me.token })
  await api(`/api/v1/mbr/points/rewards/${made.data.id}`, { method: 'PUT', token: mgr, body: { ...reward, active: false } })
  await api('/api/v1/mbr/points/settings', { method: 'PUT', token: mgr, body: before })
  assert.deepEqual(errors, [])
  await close()
})

test('响应丢失（S38-AC-05）：后台调整储值，重新打开对话框后确认结果，只有一条流水', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const user = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.user
  const total = async () => (await api(`/api/v1/mbr/admin/users/${user.code}`, { token: mgr })).data.wallet.total_fen
  const before = await total()
  const { page, errors, close } = await newPage()
  await page.goto(`${BASE}/admin/`)
  await page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  const open = async () => {
    await page.goto(`${BASE}/admin/members`)
    await page.locator('input[placeholder^="用户编号"]').fill(user.code)
    await page.getByText('查询', { exact: true }).first().click(TIMEOUT)
    await page.getByRole('button', { name: '调整储值', exact: true }).click(TIMEOUT)
  }
  await open()
  const sent = await loseFirst(page, '**/wallet-adjust')
  const dialog = page.locator('.t-dialog:visible')
  await dialog.locator('input').nth(-2).fill('1')
  await dialog.locator('input').last().fill('冒烟测试')
  await dialog.getByRole('button', { name: '确认调整', exact: true }).click(TIMEOUT)
  await dialog.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  await open()
  await dialog.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  assert.equal(await dialog.locator('.t-is-disabled', { hasText: '确认调整' }).count(), 1, '没确认之前不能再调整')
  await confirmResult(page)
  assert.equal(sent(), 2)
  assert.equal((await total()) - before, 100)
  await api(`/api/v1/mbr/admin/users/${user.id}/wallet-adjust`, { method: 'POST', token: mgr, body: { bucket: 'PRINCIPAL', amount_fen: -100, reason: '冒烟测试' } })
  assert.deepEqual(errors, [])
  await close()
})

/** 上海时间 → 毫秒 */
const shanghai = (text) => Date.parse(`${text}+08:00`)

test('营业日（S41-AC-02、03、05）：凌晨打开后台首页按前一营业日取数，跨过切日时刻自动换天，自己选的范围不变；读不到门店设置可重试', async () => {
  const { page, errors, close } = await newPage()
  await page.goto(`${BASE}/admin/`)
  await page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  const title = page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first()
  await title.waitFor(TIMEOUT)
  const asked = new Set()
  page.on('request', (r) => {
    const u = new URL(r.url())
    if (u.pathname.endsWith('/dat/overview')) asked.add(`${u.searchParams.get('start')}~${u.searchParams.get('end')}`)
  })
  const until = async (range) => {
    for (let i = 0; i < 60 && !asked.has(range); i++) await new Promise((r) => setTimeout(r, 250))
    assert.ok(asked.has(range), `应查询 ${range}，实际 ${[...asked]}`)
  }
  await page.route('**/api/v1/str/store', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ response: res, json: { ...(await res.json()), business_day_cutoff: '06:00:00' } })
  })
  await page.clock.install({ time: shanghai('2026-12-30T01:00:00') })
  await page.reload()
  await title.waitFor(TIMEOUT)
  await until('2026-12-29~2026-12-29')
  await until('2026-12-22~2026-12-22') // 上周同日
  assert.ok(![...asked].some((x) => x.includes('2026-12-30')), `不应查询 12-30：${[...asked]}`)
  await page.clock.fastForward('05:01:00')
  await until('2026-12-30~2026-12-30')
  await until('2026-12-23~2026-12-23')

  // 近 7 天跟着走
  await page.getByText('近 7 天', { exact: true }).first().click(TIMEOUT)
  await until('2026-12-24~2026-12-30')
  await page.clock.fastForward('24:00:00')
  await until('2026-12-25~2026-12-31')

  // 自己选过的范围不跟着走
  const inputs = page.locator('#m01-report .t-range-input input')
  const cell = (d) => page.locator('.t-date-picker__cell:not(.t-date-picker__cell--additional):visible', { hasText: new RegExp(`^${d}$`) }).first()
  await inputs.first().click(TIMEOUT)
  await cell(10).click(TIMEOUT)
  await cell(12).click(TIMEOUT)
  const shown = () => inputs.evaluateAll((xs) => xs.map((x) => x.value).join('~'))
  const picked = await shown()
  assert.match(picked, /^\d{4}-\d\d-10~\d{4}-\d\d-12$/)
  await until(picked)
  await page.clock.fastForward('24:00:00')
  await until('2027-01-01~2027-01-01')
  assert.equal(await shown(), picked)

  await page.unroute('**/api/v1/str/store')
  await page.route('**/api/v1/str/store', (route) => route.abort())
  await page.reload()
  for (let i = 0; i < 8; i++) {
    await page.clock.runFor(5000)
    if (await page.getByText('读取门店设置失败').count()) break
  }
  await page.getByText('读取门店设置失败').first().waitFor(TIMEOUT)
  assert.equal(await title.count(), 0)
  await page.unroute('**/api/v1/str/store')
  await page.locator('.app-content').getByRole('button', { name: '重试' }).click(TIMEOUT)
  await title.waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
  await close()
})

test('营业日（S41-AC-04）：小程序店长总览、店员工作记录凌晨按前一营业日取数', async () => {
  const { page, errors, close } = await newPage()
  await miniappLogin(page, '演示店长')
  await page.waitForURL((u) => !u.href.includes('C15Login'), TIMEOUT)
  const asked = []
  page.on('request', (r) => {
    const u = new URL(r.url())
    if (/\/(dat\/overview|me\/work)$/.test(u.pathname)) asked.push(`${u.pathname.split('/').at(-1)} ${u.searchParams.get('start')}~${u.searchParams.get('end')}`)
  })
  await page.route('**/api/v1/str/store', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ response: res, json: { ...(await res.json()), business_day_cutoff: '06:00:00' } })
  })
  await page.route('**/dat/overview/live', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ response: res, json: { ...(await res.json()), server_time: '2026-12-29T17:00:00Z' } })
  })
  await page.clock.install({ time: shanghai('2026-12-30T01:00:00') })
  const saw = async (text) => {
    for (let i = 0; i < 60 && !asked.some((x) => x.endsWith(text)); i++) await new Promise((r) => setTimeout(r, 250))
    assert.ok(asked.some((x) => x.endsWith(text)), `应查询 ${text}，实际 ${asked}`)
  }
  await page.goto(`${BASE}/m/#/manager/M01Overview/index`)
  await saw('2026-12-29~2026-12-29')
  await page.goto(`${BASE}/m/#/staff/S14Work/index`)
  await saw('2026-12-23~2026-12-29')
  assert.ok(!asked.some((x) => x.includes('2026-12-30')), `不应查询 12-30：${asked}`)
  assert.deepEqual(errors, [])
  await close()
})

test('响应丢失（S38-AC-05、08）：后台发券，重新打开页面后确认结果只发一次；不再提交前读后台现有张数', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const user = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.user
  const tpl = { kind: 'AMOUNT_OFF', name: `冒烟券 ${Date.now().toString(36)}`, config: { threshold_fen: 0, off_fen: 100 }, valid_days: 1, stackable: false }
  const made = await api('/api/v1/txn/admin/coupon-templates', { method: 'POST', token: mgr, body: { ...tpl, active: true } })
  assert.ok(made.status < 300, JSON.stringify(made.data))
  const mine = async () => (await api(`/api/v1/txn/admin/coupons?user_code=${user.code}`, { token: mgr })).data.filter((c) => c.template_id === made.data.id)
  const { page, errors, close } = await newPage()
  await page.goto(`${BASE}/admin/`)
  await page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  const dialog = page.locator('.t-dialog:visible')
  const open = async () => {
    await page.goto(`${BASE}/admin/rules`)
    await page.getByText('优惠券', { exact: true }).first().click(TIMEOUT)
    await page.getByRole('button', { name: '发券', exact: true }).click(TIMEOUT)
  }
  const issue = async () => {
    await open()
    await dialog.locator('.t-select').click(TIMEOUT)
    await page.locator('.t-select-option:visible', { hasText: tpl.name }).click(TIMEOUT)
    await dialog.locator('input[placeholder^="用户编号"]').fill(user.code)
    await dialog.getByRole('button', { name: '发放', exact: true }).click(TIMEOUT)
    await dialog.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  }
  const sent = await loseFirst(page, '**/admin/coupons/issue')
  await issue()
  await open()
  await dialog.getByText('确认结果', { exact: true }).waitFor(TIMEOUT)
  await confirmResult(page)
  assert.equal(sent(), 2)
  assert.equal((await mine()).length, 1, '只能发一张')

  // 没到后端：读到张数以后后台又变了，要按新的张数再确认一次才清除
  await page.unroute('**/admin/coupons/issue')
  await loseFirst(page, '**/admin/coupons/issue', false)
  await issue()
  await dialog.getByText('不再提交', { exact: true }).click(TIMEOUT)
  await dialog.getByText(/」1 张。/).waitFor(TIMEOUT)
  await api('/api/v1/txn/admin/coupons/issue', { method: 'POST', token: mgr, body: { template_id: made.data.id, user_code: user.code, count: 1, reason: null } })
  await dialog.getByText('确定不再提交', { exact: true }).click(TIMEOUT)
  await dialog.getByText(/」2 张。/).waitFor(TIMEOUT)
  await dialog.getByText('确定不再提交', { exact: true }).click(TIMEOUT)
  await dialog.locator('input[placeholder^="用户编号"]').waitFor(TIMEOUT)
  assert.equal((await mine()).length, 2)

  for (const c of await mine()) await api(`/api/v1/txn/admin/coupons/${c.id}/revoke`, { method: 'POST', token: mgr, body: { reason: '冒烟测试' } })
  await api(`/api/v1/txn/admin/coupon-templates/${made.data.id}`, { method: 'PUT', token: mgr, body: { ...tpl, active: false, version: made.data.version } })
  assert.deepEqual(errors, [])
  await close()
})

test('订单码：店员发起结账 → 顾客打开 /p/<支付码> → 模拟微信支付 → 付清、桌位释放', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const t = await freeTable(mgr)
  const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 2, identity_codes: [] } })
  assert.equal(reg.status, 201)
  const co = await api('/api/v1/ses/checkouts', {
    method: 'POST',
    token: mgr,
    body: { seat_ids: reg.data.seats.map((s) => s.id), end_overrides: [] }
  })
  assert.equal(co.status, 201)
  assert.equal(co.data.order.lines.length, 2)

  const cust = await newPage()
  await miniappLogin(cust.page, '演示顾客')
  await cust.page.locator('.home__status').first().waitFor(TIMEOUT) // 登录完成后再打开订单码
  await cust.page.goto(BASE + new URL(co.data.order.pay_url).pathname)
  await cust.page.reload() // hash 路由：确保带参数重新进入
  await cust.page.getByText(co.data.order.code).first().waitFor(TIMEOUT)
  await cust.page.getByText(/微信支付 ¥/).click(TIMEOUT)
  await cust.page.getByText('成功', { exact: true }).click(TIMEOUT)
  await cust.page.getByText('已付清，欢迎下次再来').first().waitFor(TIMEOUT)
  await waitReleased(mgr, t.table_id)
  assert.deepEqual(cust.errors, [])
  await cust.close()
})

test('会员中心：C-12 选档位充值 → 模拟微信支付 → 余额到账', async () => {
  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.token
  const before = (await api('/api/v1/mbr/me', { token: cust })).data.wallet.principal_fen
  const p = await newPage()
  await miniappLogin(p.page, '演示顾客')
  await p.page.locator('.home__status').first().waitFor(TIMEOUT)
  await p.page.goto(`${BASE}/m/#/customer/C12Member/index`)
  await p.page.reload()
  await p.page.getByText('充 ¥100.00', { exact: true }).click(TIMEOUT)
  await p.page.getByText('储值充值').first().waitFor(TIMEOUT)
  await p.page.getByText(/微信支付 ¥100\.00/).click(TIMEOUT)
  await p.page.getByText('成功', { exact: true }).click(TIMEOUT)
  await p.page.getByText('已付清，欢迎下次再来').first().waitFor(TIMEOUT)
  const after = (await api('/api/v1/mbr/me', { token: cust })).data.wallet.principal_fen
  assert.equal(after - before, 10000)
  assert.deepEqual(p.errors, [])
  await p.close()
})

test('储值支付：店员结账 → 顾客打开 /p/<支付码> → 储值支付 → 付清、桌位释放', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.token
  // 先充值 300（店员线下收款），保证余额够
  const top = await api('/api/v1/txn/topup-orders', { method: 'POST', token: cust, body: { amount_fen: 30000 } })
  assert.equal(top.status, 201)
  const paid = await api(`/api/v1/txn/orders/${top.data.id}/offline-payments`, {
    method: 'POST',
    token: mgr,
    body: { channel: 'CASH', amount_fen: 30000 }
  })
  assert.equal(paid.data.status, 'PAID')
  const t = await freeTable(mgr)
  const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 1, identity_codes: [] } })
  const co = await api('/api/v1/ses/checkouts', {
    method: 'POST',
    token: mgr,
    body: { seat_ids: reg.data.seats.map((s) => s.id), end_overrides: [] }
  })
  assert.equal(co.status, 201)

  const p = await newPage()
  await miniappLogin(p.page, '演示顾客')
  await p.page.locator('.home__status').first().waitFor(TIMEOUT)
  await p.page.goto(BASE + new URL(co.data.order.pay_url).pathname)
  await p.page.reload()
  await p.page.getByText(/储值支付 ¥/).click(TIMEOUT)
  await p.page.getByText('确定', { exact: true }).last().click(TIMEOUT)
  await p.page.getByText('已付清，谢谢光临').first().waitFor(TIMEOUT)
  await waitReleased(mgr, t.table_id)
  assert.deepEqual(p.errors, [])
  await p.close()
})

test('点单与退款：顾客 C-09 点柠檬茶 → 店员结账含该行 → 线下收款 → 店长部分退款', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.token
  const mine = (await api('/api/v1/ses/me/current', { token: cust })).data
  if (mine) {
    await api('/api/v1/ses/seats/remove', { method: 'POST', token: mgr, body: { seat_ids: [mine.seat_id], reason: '冒烟测试清理' } })
  }
  const idCode = (await api('/api/v1/iam/me/identity-code', { method: 'POST', token: cust })).data.text
  const t = await freeTable(mgr)
  const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, {
    method: 'POST',
    token: mgr,
    body: { count: 1, identity_codes: [idCode] }
  })
  assert.equal(reg.status, 201)
  const seatId = reg.data.seats[0].id

  const p = await newPage()
  await miniappLogin(p.page, '演示顾客')
  await p.page.locator('.home__status').first().waitFor(TIMEOUT)
  await p.page.goto(`${BASE}/m/#/customer/C09Order/index`)
  await p.page.reload()
  await p.page.locator('.row', { hasText: '柠檬茶' }).locator('.qty__btn').last().click(TIMEOUT)
  await p.page.getByText('提交点单').click(TIMEOUT)
  await p.page.getByText('我的点单').first().waitFor(TIMEOUT) // 回到 C-06
  const charges = (await api('/api/v1/ses/me/charges', { token: cust })).data
  assert.equal(charges.filter((c) => c.name === '柠檬茶').length, 1)
  assert.deepEqual(p.errors, [])
  await p.close()

  const co = await api('/api/v1/ses/checkouts', { method: 'POST', token: mgr, body: { seat_ids: [seatId], end_overrides: [] } })
  assert.equal(co.status, 201)
  const order = co.data.order
  assert.ok(order.lines.some((l) => l.kind === 'PRODUCT' && l.amount_fen === 1200))
  const paid = await api(`/api/v1/txn/orders/${order.id}/offline-payments`, {
    method: 'POST',
    token: mgr,
    body: { channel: 'CASH', amount_fen: order.total_fen }
  })
  assert.equal(paid.data.status, 'PAID')
  await waitReleased(mgr, t.table_id)

  const opts = (await api(`/api/v1/txn/orders/${order.id}/refund-options`, { token: mgr })).data.options
  assert.equal(opts[0].channel, 'CASH')
  const ref = await api(`/api/v1/txn/orders/${order.id}/refunds`, {
    method: 'POST',
    token: mgr,
    body: { payment_id: opts[0].payment_id, amount_fen: 600, reason: '冒烟测试：半杯' }
  })
  assert.equal(ref.status, 200)
  assert.equal(ref.data.refunded_fen, 600)
  assert.equal(ref.data.refunds[0].status, 'SUCCEEDED')
})

test('会员码用过即作废（S45-AC-04、05）：点一下换新码；扣储值前金额变了不扣，核对后再扣；用过的码不能再用', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  let issued = 0
  c.page.on('response', (r) => r.url().endsWith('/me/identity-code') && issued++)
  await c.page.locator('.tab-bar__code').click(TIMEOUT)
  const refresh = c.page.getByText(/动态码 · \d+ 秒后自动刷新，点这里马上换/).first()
  await refresh.waitFor(TIMEOUT)
  assert.equal(issued, 1)
  await refresh.click(TIMEOUT)
  await refresh.waitFor(TIMEOUT)
  for (let i = 0; i < 40 && issued < 2; i++) await new Promise((r) => setTimeout(r, 100))
  assert.equal(issued, 2)
  assert.deepEqual(c.errors, [])
  await c.close()

  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: `mock:s45-${Date.now()}` } })).data.token
  const top = await api('/api/v1/txn/topup-orders', { method: 'POST', token: cust, body: { amount_fen: 30000 } })
  await api(`/api/v1/txn/orders/${top.data.id}/offline-payments`, { method: 'POST', token: mgr, body: { channel: 'CASH', amount_fen: 30000 } })
  const t = await freeTable(mgr)
  const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 1, identity_codes: [] } })
  const co = await api('/api/v1/ses/checkouts', { method: 'POST', token: mgr, body: { seat_ids: reg.data.seats.map((s) => s.id), end_overrides: [] } })
  const read = async () => (await api(`/api/v1/txn/orders/${co.data.order.id}`, { token: mgr })).data

  const p = await newPage()
  let code = ''
  p.page.on('dialog', (d) => d.accept(code))
  await miniappLogin(p.page, '演示店长')
  await p.page.waitForURL((u) => !u.href.includes('C15Login'), TIMEOUT)
  await p.page.goto(`${BASE}/m/#/staff/S07Checkout/index?id=${co.data.id}`)
  await p.page.reload()
  await p.page.getByText('扫会员码扣储值', { exact: true }).first().waitFor(TIMEOUT)
  // 页面打开后，另一个店员打了 9 折
  const less = await api(`/api/v1/txn/orders/${co.data.order.id}/adjust`, { method: 'POST', token: mgr, body: { kind: 'DISCOUNT', rate_pct: 90, reason: '冒烟测试' } })
  assert.equal(less.status, 200, JSON.stringify(less.data))
  code = (await api('/api/v1/iam/me/identity-code', { method: 'POST', token: cust })).data.text
  const charge = async (fen) => {
    await p.page.getByText('扫会员码扣储值', { exact: true }).first().click(TIMEOUT)
    await p.page.getByText(`从顾客储值扣款支付 ¥${(fen / 100).toFixed(2)}`).last().waitFor(TIMEOUT)
    await modalOk(p.page)
  }
  await charge(co.data.order.due_fen)
  await p.page.getByText('订单金额已经变了，请核对新的金额再扣').first().waitFor(TIMEOUT)
  assert.equal((await read()).payments.length, 0)
  // 页面换成新金额后再扣；没扣成，同一个码还能用
  await p.page.locator('.option', { hasText: '扫会员码扣储值' }).first().waitFor(TIMEOUT)
  await p.page.getByText(`¥${(less.data.due_fen / 100).toFixed(2)}`).first().waitFor(TIMEOUT)
  await p.page.waitForTimeout(500)
  await charge(less.data.due_fen)
  for (let i = 0; i < 60 && (await read()).status !== 'PAID'; i++) await new Promise((r) => setTimeout(r, 250))
  assert.equal((await read()).status, 'PAID')
  const again = await api('/api/v1/iam/identity-codes/resolve', { method: 'POST', token: mgr, body: { text: code } })
  assert.equal(again.data.code ?? again.data.error?.code, 'IAM_IDENTITY_CODE_EXPIRED', JSON.stringify(again.data))
  await waitReleased(mgr, t.table_id)
  assert.deepEqual(p.errors.filter((e) => !/409/.test(e)), [])
  await p.close()
})

test('线下退款登记（S42-AC-07）：储值付款人注销后，小程序和后台都要先选退款方式才能登记，退款列表有经手人', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const gone = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: `mock:s42-${Date.now()}` } })).data
  const cust = gone.token
  const top = await api('/api/v1/txn/topup-orders', { method: 'POST', token: cust, body: { amount_fen: 30000 } })
  await api(`/api/v1/txn/orders/${top.data.id}/offline-payments`, { method: 'POST', token: mgr, body: { channel: 'CASH', amount_fen: 30000 } })
  const t = await freeTable(mgr)
  const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 1, identity_codes: [] } })
  const co = await api('/api/v1/ses/checkouts', { method: 'POST', token: mgr, body: { seat_ids: reg.data.seats.map((s) => s.id), end_overrides: [] } })
  const order = co.data.order
  const paid = await api(`/api/v1/txn/pay/${order.pay_url.split('/').at(-1)}/wallet`, { method: 'POST', token: cust })
  assert.equal(paid.status, 200, JSON.stringify(paid.data))
  await waitReleased(mgr, t.table_id)
  // 余额清零才能注销
  const left = (await api('/api/v1/mbr/me', { token: cust })).data.wallet
  for (const [bucket, fen] of [['PRINCIPAL', left.principal_fen], ['BONUS', left.bonus_fen]]) {
    if (fen) await api(`/api/v1/mbr/admin/users/${gone.user.id}/wallet-adjust`, { method: 'POST', token: mgr, body: { bucket, amount_fen: -fen, reason: '冒烟测试' } })
  }
  const bye = await api('/api/v1/iam/me/deletion', { method: 'POST', token: cust })
  assert.equal(bye.status, 204, JSON.stringify(bye.data))
  const read = async () => (await api(`/api/v1/txn/orders/${order.id}`, { token: mgr })).data

  const p = await newPage()
  await miniappLogin(p.page, '演示店长')
  await p.page.waitForURL((u) => !u.href.includes('C15Login'), TIMEOUT)
  await p.page.goto(`${BASE}/m/#/staff/S07Checkout/index?id=${co.data.id}`)
  await p.page.reload()
  await p.page.getByText('退款', { exact: true }).first().click(TIMEOUT)
  await p.page.getByText('付款人已注销账号，不能退回储值').first().waitFor(TIMEOUT)
  await p.page.locator('input[placeholder="退款金额（元）"]').fill('1')
  await p.page.locator('input[placeholder="原因（必填）"]').fill('冒烟测试')
  await p.page.getByText('确认退款', { exact: true }).click(TIMEOUT)
  await p.page.getByText('请选择退款方式', { exact: true }).nth(1).waitFor(TIMEOUT)
  assert.equal((await read()).refunds.length, 0)
  await p.page.getByText('请选择退款方式', { exact: true }).first().click(TIMEOUT)
  await p.page.locator('.weui-picker__action', { hasText: '确定' }).last().click(TIMEOUT)
  await p.page.getByText('退款方式：现金', { exact: true }).waitFor(TIMEOUT)
  await p.page.getByText('确认退款', { exact: true }).click(TIMEOUT)
  await p.page.getByText('登记线下退款：现金 ¥1.00').first().waitFor(TIMEOUT)
  await p.page.getByText('确定', { exact: true }).last().click(TIMEOUT)
  for (let i = 0; i < 40 && !(await read()).refunds.length; i++) await new Promise((r) => setTimeout(r, 250))
  assert.deepEqual((await read()).refunds.map((r) => [r.channel, r.amount_fen, r.status]), [['CASH', 100, 'SUCCEEDED']])
  assert.deepEqual(p.errors, [])
  await p.close()

  const a = await newPage()
  await a.page.goto(`${BASE}/admin/`)
  await a.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await a.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await a.page.goto(`${BASE}/admin/finance`)
  await a.page.locator('.t-tabs__nav-item', { hasText: '退款' }).click(TIMEOUT)
  const row = a.page.locator('tr', { hasText: order.code }).first()
  await row.getByText('现金（原储值支付）').waitFor(TIMEOUT)
  assert.match(await row.innerText(), /店长/)
  await row.click(TIMEOUT)
  await a.page.locator('.t-drawer').getByRole('button', { name: '退款', exact: true }).click(TIMEOUT)
  const dialog = a.page.locator('.t-dialog:visible')
  await dialog.getByText('付款人已注销账号，不能退回储值').waitFor(TIMEOUT)
  await dialog.locator('input[placeholder="退款原因（必填）"]').fill('冒烟测试')
  await dialog.getByRole('button', { name: '确认退款' }).click(TIMEOUT)
  await a.page.locator('.t-message', { hasText: '请选择退款方式' }).waitFor(TIMEOUT)
  await dialog.locator('input[placeholder="请选择退款方式"]').click(TIMEOUT)
  await a.page.locator('.t-select-option:visible', { hasText: '店内收款码' }).click(TIMEOUT)
  await dialog.getByRole('button', { name: '确认退款' }).click(TIMEOUT)
  for (let i = 0; i < 40 && (await read()).refunds.length < 2; i++) await new Promise((r) => setTimeout(r, 250))
  assert.deepEqual((await read()).refunds.map((r) => r.channel), ['CASH', 'OTHER_OFFLINE'])
  assert.deepEqual(a.errors, [])
  await a.close()
})

test('对账与账单：后台收入日报、对账分页；现金对账；顾客 C-13 我的账单', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const day = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })
  const rep = await api(`/api/v1/txn/reports/daily?from=${day}&to=${day}`, { token: mgr })
  assert.equal(rep.status, 200)
  assert.equal(rep.data.days.length, 1)
  // 营业日按切日时刻划分，凌晨跑时"今天"可能还没到；对昨天对账总是可以的
  const yesterday = new Date(Date.now() - 86400000).toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })
  const recon = await api('/api/v1/txn/reconciliations', {
    method: 'POST',
    token: mgr,
    body: { channel: 'CASH', business_day: yesterday, counted_fen: 0 }
  })
  assert.equal(recon.status, 201)
  assert.equal(recon.data.items.length, 1)

  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/finance`)
  await admin.page.getByText('收入日报', { exact: true }).click(TIMEOUT)
  await admin.page.getByText('经营收入', { exact: true }).first().waitFor(TIMEOUT)
  await admin.page.getByText('对账', { exact: true }).click(TIMEOUT)
  await admin.page.getByText('新建对账').waitFor(TIMEOUT)
  assert.deepEqual(admin.errors, [])
  await admin.close()

  const cust = await newPage()
  await miniappLogin(cust.page, '演示顾客')
  await cust.page.locator('.home__status').first().waitFor(TIMEOUT)
  await cust.page.goto(`${BASE}/m/#/customer/C13Bills/index`)
  await cust.page.reload()
  await cust.page.getByText(/已付清|还没有账单/).first().waitFor(TIMEOUT)
  assert.deepEqual(cust.errors, [])
  await cust.close()
})

test('在桌与归位：顾客扫盒子码登记到我的桌 → C-06 显示 → 桌位释放转待归位 → 店员 S-05 批量归位', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const custLogin = await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })
  const cust = custLogin.data.token
  const mine = (await api('/api/v1/ses/me/current', { token: cust })).data
  if (mine) {
    const r = await api('/api/v1/ses/seats/remove', { method: 'POST', token: mgr, body: { seat_ids: [mine.seat_id], reason: '冒烟测试清理' } })
    assert.equal(r.status, 200)
  }
  // 店长把演示顾客登记到一张空桌；准备一盒在架库存和它的盒子码
  const t = await freeTable(mgr)
  const code = (await api('/api/v1/iam/me/identity-code', { method: 'POST', token: cust })).data.text
  const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 1, identity_codes: [code] } })
  assert.equal(reg.status, 201)
  // 选基础作品：扩展登记到没有基础版的桌会停在 C-03 显示兼容提示（AC-09），不跳 C-06
  const bases = (await api('/api/v1/gam/titles?kind=BASE', { token: mgr })).data
  let copy
  for (const t of bases) {
    copy = (await api(`/api/v1/gam/copies?status=ON_SHELF&title_id=${t.id}&limit=1`, { token: mgr })).data[0]
    if (copy) break
  }
  assert.ok(copy, '需要一盒在架的基础作品')
  const tag = await api(`/api/v1/gam/copies/${copy.id}/tags`, { method: 'POST', token: mgr, body: { kind: 'QR' } })
  assert.equal(tag.status, 201)

  // 顾客：打开盒子码 → 点"登记到我的桌" → 游玩中心看到这款
  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  await c.page.goto(BASE + new URL(tag.data.url).pathname)
  await c.page.getByText(/登记到我的桌/).first().click(TIMEOUT)
  // H5 的页面栈里 C-03 仍在（隐藏），所以只在"本桌桌游"卡片里找
  await c.page.locator('.card', { hasText: '本桌桌游' }).getByText(copy.title_name).first().waitFor(TIMEOUT)
  assert.deepEqual(c.errors, [])
  await c.close()

  // 移走玩家 → 桌位释放 → 订阅者把桌游转为待归位
  const seatId = (await api('/api/v1/ses/me/current', { token: cust })).data.seat_id
  const rm = await api('/api/v1/ses/seats/remove', { method: 'POST', token: mgr, body: { seat_ids: [seatId], reason: '冒烟测试释放' } })
  assert.equal(rm.status, 200)
  await waitReleased(mgr, t.table_id)
  for (let i = 0; i < 30; i++) {
    const s = (await api(`/api/v1/gam/copies/${copy.id}`, { token: mgr })).data.status
    if (s === 'TO_RESHELVE') break
    if (i === 29) assert.fail(`桌位释放后桌游没有转为待归位：${s}`)
    await new Promise((r) => setTimeout(r, 500))
  }

  // 店员：S-05 待办 → 待归位页签 → 选中 → 归位
  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  await staff.page.waitForURL(/S01Tables/, TIMEOUT)
  await staff.page.goto(`${BASE}/m/#/staff/S05Games/index`)
  // 让"在架"的响应比"待归位"晚到，确认切页签后不会被前一个页签的结果盖掉
  let late = 0
  await staff.page.route(/\/api\/v1\/gam\/copies\?.*status=ON_SHELF/, async (route) => {
    await new Promise((r) => setTimeout(r, 2000))
    await route.continue().catch(() => {})
    late++
  })
  await staff.page.reload()
  await staff.page.locator('.chips .chip', { hasText: '待归位' }).first().click(TIMEOUT)
  // S14f：待归位列表点勾选框多选（点名称进 S-06）
  const row = staff.page.locator('.game-copy', { hasText: copy.code }).first()
  for (let i = 0; i < 20 && !late; i++) await new Promise((r) => setTimeout(r, 500))
  await staff.page.waitForTimeout(500)
  await row.getByText(/原在/).first().waitFor(TIMEOUT)
  await row.locator('.check').click(TIMEOUT)
  await staff.page.getByText('批量归位', { exact: true }).first().click(TIMEOUT)
  await staff.page.getByText('确定').last().click(TIMEOUT)
  await staff.page.getByText(/已归位/).first().waitFor(TIMEOUT)
  assert.equal((await api(`/api/v1/gam/copies/${copy.id}`, { token: mgr })).data.status, 'ON_SHELF')
  assert.deepEqual(staff.errors, [])
  await staff.close()
})

/** 上海时区明天的 "YYYY-MM-DD" 和该日 19:00 的 ISO（测试门店每天 12:00~次日 02:00 营业） */
function tomorrowAt19() {
  const d = new Date(Date.now() + 8 * 3600e3 + 24 * 3600e3)
  const day = d.toISOString().slice(0, 10)
  return { day, iso: new Date(`${day}T19:00:00+08:00`).toISOString() }
}

test('预约：顾客建预约 → C-10 显示 → 取消；店员代建并预留桌位 → S-10 列表显示', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.token
  const { day, iso } = tomorrowAt19()
  const made = await api('/api/v1/rsv/reservations', { method: 'POST', token: cust, body: { start_at: iso, minutes: 120, party_size: 3 } })
  assert.equal(made.status, 201, JSON.stringify(made.data))
  assert.equal(made.data.status, 'CONFIRMED')

  // 顾客：C-10 看到预约 → 取消
  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  await c.page.goto(`${BASE}/m/#/customer/C10Party/index`)
  const card = c.page.locator('.card', { hasText: `${day.slice(5)} 19:00~21:00` })
  await card.getByText('3 人 · 2 小时').first().waitFor(TIMEOUT)
  await card.getByText('取消预约').first().click(TIMEOUT)
  await c.page.getByText('确定').last().click(TIMEOUT)
  await card.getByText('已取消').first().waitFor(TIMEOUT)
  assert.deepEqual(c.errors, [])
  await c.close()

  // 店员：代建并预留一张桌（接口），S-10 按日期打开能看到
  const t = await freeTable(mgr)
  const held = await api('/api/v1/rsv/staff/reservations', {
    method: 'POST',
    token: mgr,
    body: { start_at: iso, minutes: 180, party_size: 5, held_table_id: t.table_id, note: '冒烟测试' }
  })
  assert.equal(held.status, 201, JSON.stringify(held.data))
  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  await staff.page.waitForURL(/S01Tables/, TIMEOUT)
  await staff.page.goto(`${BASE}/m/#/staff/S10Reservations/index?day=${day}`)
  await staff.page.reload()
  const row = staff.page.locator('.card', { hasText: '备注：冒烟测试' })
  await row.getByText(`预留 ${t.code}`, { exact: false }).first().waitFor(TIMEOUT)
  assert.deepEqual(staff.errors, [])
  await staff.close()
  const out = await api(`/api/v1/rsv/reservations/${held.data.id}/cancel`, { method: 'POST', token: mgr, body: { reason: '冒烟测试清理' } })
  assert.equal(out.status, 200)
})

test('拼团：接口发起 → 顾客 C-10 大厅看到 → 详情加入 → 成团；S-10 拼团分页显示', async () => {
  const org = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:smoke-organizer' } })).data.token
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const { day, iso } = tomorrowAt19()
  // 重复跑时先取消上次留下的、还没成团的拼团（每人同时最多发起 2 个）
  for (const p of (await api('/api/v1/rsv/me/parties', { token: org })).data) {
    if (p.status === 'OPEN') await api(`/api/v1/rsv/parties/${p.id}/cancel`, { method: 'POST', token: org, body: {} })
  }
  const made = await api('/api/v1/rsv/parties', {
    method: 'POST',
    token: org,
    body: { start_at: iso, minutes: 150, min_size: 2, max_size: 4, beginner_friendly: true, intro: '冒烟拼团' }
  })
  assert.equal(made.status, 201, JSON.stringify(made.data))
  assert.equal(made.data.status, 'OPEN')

  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  await c.page.goto(`${BASE}/m/#/customer/C10Party/index`)
  await c.page.getByText('拼团', { exact: true }).first().click(TIMEOUT)
  await c.page.getByText('新手友好', { exact: true }).first().click(TIMEOUT)
  const card = c.page.locator('.card', { hasText: `${day.slice(5)} 19:00~21:30` })
  await card.first().click(TIMEOUT)
  await c.page.getByText('冒烟拼团').first().waitFor(TIMEOUT)
  // 重复跑时同一时段会有之前的拼团，直接打开这次发起的那个去加入
  await c.page.goto(`${BASE}/m/#/customer/PartyDetail/index?id=${made.data.id}`)
  await c.page.reload()
  await c.page.getByText('加入拼团').first().click(TIMEOUT)
  await c.page.getByText('已成团').first().waitFor(TIMEOUT)
  assert.deepEqual(c.errors, [])
  await c.close()

  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  await staff.page.waitForURL(/S01Tables/, TIMEOUT)
  await staff.page.goto(`${BASE}/m/#/staff/S10Reservations/index?day=${day}`)
  await staff.page.reload()
  await staff.page.getByText(/^拼团 \d+$/).first().click(TIMEOUT)
  await staff.page.locator('.card', { hasText: '2 人已加入' }).first().waitFor(TIMEOUT)
  assert.deepEqual(staff.errors, [])
  await staff.close()
  const out = await api(`/api/v1/rsv/parties/${made.data.id}/cancel`, { method: 'POST', token: mgr, body: { reason: '冒烟测试清理' } })
  assert.equal(out.status, 200, JSON.stringify(out.data))
})

test('工单：顾客 C-06 呼叫店员 → 店员 S-08 实时看到 → 领取 → 完成；S-09 未读数', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.token
  const mine = (await api('/api/v1/ses/me/current', { token: cust })).data
  if (mine) {
    const r = await api('/api/v1/ses/seats/remove', { method: 'POST', token: mgr, body: { seat_ids: [mine.seat_id], reason: '冒烟测试清理' } })
    assert.equal(r.status, 200)
  }
  const t = await freeTable(mgr)
  const code = (await api('/api/v1/iam/me/identity-code', { method: 'POST', token: cust })).data.text
  const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 1, identity_codes: [code] } })
  assert.equal(reg.status, 201)

  // 店员先打开 S-08（实时连接建立），再由顾客呼叫
  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  await staff.page.waitForURL(/S01Tables/, TIMEOUT)
  await staff.page.goto(`${BASE}/m/#/staff/S08Messages/index`)
  await staff.page.reload()
  await staff.page.getByText('待领取').first().waitFor(TIMEOUT)

  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  await c.page.goto(`${BASE}/m/#/customer/C06Play/index`)
  await c.page.reload()
  await c.page.getByText('呼叫店员', { exact: true }).first().click(TIMEOUT)
  // S16：服务小卡上名称和状态分两行
  await c.page.locator('.c06__call', { hasText: '呼叫店员' }).getByText('待处理').first().waitFor(TIMEOUT)

  // 店员不刷新页面就看到新工单（SSE 信号）
  const card = staff.page.locator('.card', { hasText: `${t.code} · 呼叫店员` }).first()
  await card.waitFor(TIMEOUT)
  await card.getByText('领取', { exact: true }).click(TIMEOUT)
  await staff.page.getByText('已领取').first().waitFor(TIMEOUT)
  await staff.page.getByText('我的', { exact: true }).first().click(TIMEOUT)
  const mineCard = staff.page.locator('.card', { hasText: `${t.code} · 呼叫店员` }).first()
  await mineCard.getByText('完成', { exact: true }).click(TIMEOUT)
  await staff.page.getByText('已完成').first().waitFor(TIMEOUT)
  const left = (await api('/api/v1/ops/me/tickets', { token: cust })).data
  assert.ok(!left.some((x) => x.type === 'CALL' && x.status !== 'DONE'), '完成后顾客不应还有待处理的呼叫')

  // S-09 未读数：消息中心的通知已读；店长没打开过 → 有未读
  const unread = (await api('/api/v1/plt/notifications/unread-count', { token: mgr })).data.count
  assert.ok(unread >= 1)
  assert.deepEqual(staff.errors, [])
  assert.deepEqual(c.errors, [])
  await staff.close()
  await c.close()
  await api('/api/v1/ses/seats/remove', { method: 'POST', token: mgr, body: { seat_ids: [(await api('/api/v1/ses/me/current', { token: cust })).data.seat_id], reason: '冒烟测试释放' } })
})

test('清单与交接班：店员 S-11 勾选检查项 → S-12 交班 → 店长接班后店员页实时显示；快速登记可删', async () => {
  const login = async (code) => (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code } })).data.token
  const mgr = await login('mock:demo-manager')
  const stf = await login('mock:demo-staff')
  // 清掉残留的待接班
  for (const h of (await api('/api/v1/ops/handovers', { token: mgr })).data.filter((x) => x.status === 'PENDING')) {
    const r = await api(`/api/v1/ops/handovers/${h.id}/${h.mine ? 'cancel' : 'acknowledge'}`, { method: 'POST', token: mgr })
    assert.equal(r.status, 200)
  }
  const [card] = (await api('/api/v1/ops/checklists/today', { token: stf })).data
  assert.ok(card, '种子数据应有检查清单')
  const item = card.items[0]
  await api(`/api/v1/ops/checklists/${card.template_id}/items/${item.key}`, { method: 'POST', token: stf, body: { done: false } })

  const s = await newPage()
  await miniappLogin(s.page, '演示店员')
  await s.page.waitForURL(/S01Tables/, TIMEOUT)
  await s.page.goto(`${BASE}/m/#/staff/S11Checklist/index`)
  await s.page.reload()
  await s.page.getByText(item.text, { exact: true }).first().click(TIMEOUT)
  await s.page.locator('.list__row', { hasText: item.text }).getByText('演示店员').first().waitFor(TIMEOUT)
  const after = (await api('/api/v1/ops/checklists/today', { token: stf })).data.find((c) => c.template_id === card.template_id)
  assert.equal(after.items.find((i) => i.key === item.key).done, true)

  await s.page.goto(`${BASE}/m/#/staff/S12Handover/index`)
  await s.page.reload()
  await s.page.locator('textarea[placeholder*="交班备注"]').fill('冒烟交班')
  await s.page.getByText('我要交班', { exact: true }).first().click(TIMEOUT)
  await s.page.getByText('演示店员 交班，等待接班').first().waitFor(TIMEOUT)
  const pending = (await api('/api/v1/ops/handovers', { token: mgr })).data.find((x) => x.status === 'PENDING')
  assert.equal((await api(`/api/v1/ops/handovers/${pending.id}/acknowledge`, { method: 'POST', token: mgr })).status, 200)
  // 不刷新页面，实时信号带来接班结果
  await s.page.getByText('演示店员 → 演示店长').first().waitFor(TIMEOUT)

  const reg = await api('/api/v1/ops/registrations', { method: 'POST', token: stf, body: { kind: 'UNMET', unmet: { kind: 'TABLE_FULL', party_size: 3 } } })
  assert.equal(reg.status, 201)
  assert.equal(reg.data.deletable, true)
  assert.equal((await api(`/api/v1/ops/registrations/UNMET/${reg.data.id}`, { method: 'DELETE', token: stf })).status, 204)
  assert.deepEqual(s.errors, [])
  await s.close()
})

test('店铺状况与埋点：顾客浏览 C-02 → 埋点批量上报；后台 M-01 显示三个区块，M-02 埋点页签看到搜索事件', async () => {
  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  await c.page.goto(`${BASE}/m/#/customer/C19AllGames/index`)
  // 攒 10 秒发一批
  const sent = c.page.waitForResponse((r) => r.url().includes('/api/v1/dat/track') && r.request().method() === 'POST', { timeout: 20_000 })
  await c.page.reload()
  const res = await sent
  assert.equal(res.status(), 200)
  assert.ok((await res.json()).accepted >= 1)
  assert.deepEqual(c.errors, [])
  await c.close()

  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  for (const text of ['在店人数', '营收与收款', '客流与桌位', '在店人数（每 15 分钟）', '热门桌游前 10']) {
    await admin.page.getByText(text).first().waitFor(TIMEOUT)
  }
  await admin.page.goto(`${BASE}/admin/analytics`)
  await admin.page.getByText('埋点', { exact: true }).first().click(TIMEOUT)
  // 数据多的环境里搜索事件可能不在第一页
  await admin.page.getByText('page_view').first().waitFor(TIMEOUT)
  const next = admin.page.locator('.t-pagination__btn-next:not(.t-is-disabled):visible').first()
  while (!(await admin.page.getByText('game_search').first().isVisible()) && (await next.count())) await next.click(TIMEOUT)
  await admin.page.getByText('game_search').first().waitFor(TIMEOUT)
  await admin.page.getByText('指标字典', { exact: true }).first().click(TIMEOUT)
  await admin.page.getByText('桌位利用率').first().waitFor(TIMEOUT)
  assert.deepEqual(admin.errors, [])
  await admin.close()
})

test('S47：后台首页读不出来时不显示 0，点重试后恢复；没有权限和旧数据分开写明', async () => {
  const admin = await newPage()
  let mode = 'fail'
  const answer = { fail: { status: 500, json: { code: 'CORE_INTERNAL', message: '服务出错' } }, denied: { status: 403, json: { code: 'IAM_FORBIDDEN', message: '没有权限' } }, none: { status: 200, json: [] } }
  await admin.page.route('**/api/v1/ops/exceptions**', (r) => r.fulfill(answer[mode]))
  await admin.page.route('**/api/v1/ops/tickets**', (r) => r.fulfill(answer.none))
  // 前面的用例可能留下多收的订单（S52），这里不算
  await admin.page.route('**/api/v1/txn/orders?**overpay_pending=true**', (r) => r.fulfill(answer.none))
  // 总营收比各小时之和多 6.64 元：小时图下写明是会员卡摊销
  await admin.page.route('**/api/v1/dat/overview?**', async (r) => {
    const res = await r.fetch()
    const body = await res.json()
    const m = body.current.money
    m.report.revenue_fen = (m.revenue_hourly ?? []).reduce((a, h) => a + h.revenue_fen, 0) + 664
    await r.fulfill({ response: res, json: body })
  })
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  const card = admin.page.locator('.m01-kpi', { hasText: '待处理' })
  const alert = admin.page.locator('.app-load-error')
  await card.getByText('异常 没读出来 · 工单 0').waitFor(TIMEOUT)
  assert.equal(await card.locator('.m01-kpi__value').innerText(), '—')
  await admin.page.getByText('异常没有读出来，这里不全').waitFor(TIMEOUT)
  await admin.page.getByText('总营收里另有 ¥6.64 是会员卡摊销').waitFor(TIMEOUT)
  await alert.waitFor(TIMEOUT)

  mode = 'none'
  await alert.getByText('重试').click(TIMEOUT)
  await card.getByText('异常 0 · 工单 0').waitFor(TIMEOUT)
  assert.equal(await card.locator('.m01-kpi__value').innerText(), '0')
  await alert.waitFor({ state: 'detached', ...TIMEOUT })

  // 读过一次之后再失败：保留原来的数字，写明可能不是最新
  await admin.page.locator('.app-nav__item', { hasText: '财务' }).click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '财务' }).first().waitFor(TIMEOUT)
  mode = 'fail'
  await admin.page.locator('.app-nav__item', { hasText: '店铺状况' }).click(TIMEOUT)
  await card.getByText('异常 0 · 工单 0 · 多收 0 · 可能不是最新').waitFor(TIMEOUT)

  mode = 'denied'
  await admin.page.reload()
  await card.getByText('异常 无权限 · 工单 0').waitFor(TIMEOUT)
  assert.equal(await alert.count(), 0)
  await admin.page.unrouteAll({ behavior: 'ignoreErrors' })
  await admin.close()
})

test('S47：后台订单能一直加载到最后，没有漏的', async () => {
  const all = Array.from({ length: 205 }, (_, i) => ({ id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`, code: `S47-${i}`, pay_code: 'x', business_day: '2026-12-01', source_type: 'CHECKOUT', status: 'PAID', total_fen: 100, paid_fen: 100, refunded_fen: 0, created_at: '2026-12-01T10:00:00Z' }))
  const admin = await newPage()
  await admin.page.route('**/api/v1/txn/orders?**', (r) => {
    const q = new URL(r.request().url()).searchParams
    const from = all.findIndex((o) => o.id === q.get('before_id')) + 1
    return r.fulfill({ json: all.slice(from, from + Number(q.get('limit'))) })
  })
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.m01-kpi').first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/finance`)
  for (const n of [100, 200]) {
    await admin.page.getByText(`已显示 ${n} 张，还有更早的`).waitFor(TIMEOUT)
    await admin.page.getByText('加载更多', { exact: true }).click(TIMEOUT)
  }
  await admin.page.getByText('共 205 张，已全部显示').waitFor(TIMEOUT)
  const codes = await admin.page.locator('tbody tr td:first-child').allInnerTexts()
  assert.deepEqual(codes.filter((c) => c.startsWith('S47-')), all.map((o) => o.code))
  assert.deepEqual(admin.errors, [])
  await admin.close()
})

test('个人数据：顾客 C-11 进入 C-14 → 统计与报告列表', async () => {
  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  await c.page.goto(`${BASE}/m/#/customer/C11Me/index`)
  const stats = c.page.waitForResponse((r) => r.url().includes('/api/v1/dat/me/stats'), TIMEOUT)
  await c.page.getByText('个人数据', { exact: true }).first().click(TIMEOUT)
  assert.equal((await stats).status(), 200)
  await c.page.getByText('月度 / 年度报告').first().waitFor(TIMEOUT)
  await c.page.getByText(/时长与到店|还没有游玩记录/).first().waitFor(TIMEOUT)
  assert.deepEqual(c.errors, [])
  await c.close()
})

test('数据质量与导出：后台 M-11 覆盖率和质量问题；M-13 导出玩家明细 CSV、备份列表', async () => {
  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/data-quality`)
  for (const text of ['每日采集覆盖率', '质量问题', '检查阈值']) {
    await admin.page.getByText(text).first().waitFor(TIMEOUT)
  }
  await admin.page.goto(`${BASE}/admin/system`)
  await admin.page.getByText('数据库备份').first().waitFor(TIMEOUT)
  const res = admin.page.waitForResponse((r) => r.url().includes('/api/v1/dat/exports/seats'), TIMEOUT)
  await admin.page.getByText('导出 CSV').first().click(TIMEOUT)
  const r = await res
  assert.equal(r.status(), 200)
  assert.ok((await r.text()).includes('营业日,桌号'))
  assert.deepEqual(admin.errors, [])
  await admin.close()
})

test('优惠券：后台 M-06 自动优惠、优惠券分页；店长发券 → 顾客 C-07 选券 → 付清 → C-16 已使用', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.token
  const me = (await api('/api/v1/iam/me', { token: cust })).data
  const name = `冒烟减1元${randomUUID().slice(0, 4)}`
  const tpl = await api('/api/v1/txn/admin/coupon-templates', {
    method: 'POST',
    token: mgr,
    body: { kind: 'AMOUNT_OFF', name, config: { threshold_fen: 0, off_fen: 100 }, valid_days: 7 }
  })
  assert.equal(tpl.status, 201)
  const issued = await api('/api/v1/txn/admin/coupons/issue', { method: 'POST', token: mgr, body: { template_id: tpl.data.id, user_code: me.code } })
  assert.equal(issued.status, 201)

  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/rules`)
  await admin.page.getByText('促销', { exact: true }).click(TIMEOUT)
  await admin.page.getByText('新建自动优惠').first().waitFor(TIMEOUT)
  await admin.page.getByText('优惠券', { exact: true }).click(TIMEOUT)
  await admin.page.getByText(name).first().waitFor(TIMEOUT)
  assert.deepEqual(admin.errors, [])
  await admin.close()

  const t = await freeTable(mgr)
  const reg = await api(`/api/v1/ses/tables/${t.table_id}/players`, { method: 'POST', token: mgr, body: { count: 1, identity_codes: [] } })
  const co = await api('/api/v1/ses/checkouts', { method: 'POST', token: mgr, body: { seat_ids: [reg.data.seats[0].id], end_overrides: [] } })
  assert.equal(co.status, 201)
  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  await c.page.goto(BASE + new URL(co.data.order.pay_url).pathname)
  await c.page.reload()
  await c.page.getByText(co.data.order.code).first().waitFor(TIMEOUT)
  await c.page.getByText('选券 ›').first().click(TIMEOUT)
  await c.page.getByText(name).first().click(TIMEOUT)
  await c.page.getByText(`优惠券 · ${name}`).first().waitFor(TIMEOUT)
  await c.page.getByText(/微信支付 ¥/).click(TIMEOUT)
  await c.page.getByText('成功', { exact: true }).click(TIMEOUT)
  await c.page.getByText('已付清，欢迎下次再来').first().waitFor(TIMEOUT)
  await waitReleased(mgr, t.table_id)
  await c.page.goto(`${BASE}/m/#/customer/C16Coupons/index`)
  await c.page.reload()
  await c.page.getByText(/已使用/).first().waitFor(TIMEOUT)
  assert.deepEqual(c.errors, [])
  await c.close()
})

test('门店地图与想玩清单：C-01 地图；C-03 加入想玩 → C-04；后台 M-04 地图编辑器、M-12 导出、M-13 系统状态', async () => {
  const floor = await api('/api/v1/gam/floor')
  assert.equal(floor.status, 200)
  assert.ok(floor.data.elements.length > 0, '种子数据里有演示地图')
  const titles = (await api('/api/v1/gam/titles')).data
  const title = titles[0]

  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  // S14h-AC-07：定稿画法的立体图（可点的桌面、圆环图例）
  await c.page.locator('.m3__p--table').first().waitFor(TIMEOUT)
  await c.page.locator('.m3-legend').first().waitFor(TIMEOUT)
  await c.page.goto(`${BASE}/m/#/customer/C03Game/index?id=${title.id}`)
  await c.page.reload()
  await c.page.getByText(title.name).first().waitFor(TIMEOUT)
  const wish = c.page.locator('.c03__wish').first()
  if (!(await wish.textContent()).includes('已想玩')) await wish.click(TIMEOUT)
  await c.page.getByText('已想玩', { exact: true }).first().waitFor(TIMEOUT)
  await c.page.goto(`${BASE}/m/#/customer/C04Wishlist/index`)
  await c.page.reload()
  await c.page.getByText(`${title.name} ›`).first().waitFor(TIMEOUT)
  assert.deepEqual(c.errors, [])
  await c.close()

  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await admin.page.getByText(/实时桌况/).first().waitFor(TIMEOUT)
  // S14h：后台和顾客首页同一套地图
  await admin.page.locator('.m3__p--table').first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/store`)
  await admin.page.getByText('地图编辑器', { exact: true }).click(TIMEOUT)
  await admin.page.getByText('保存地图').first().waitFor(TIMEOUT)
  // 版本 0 是还没加载完；这时加的楼层会被加载结果盖掉
  await admin.page.getByText(/个元素 · 版本 [1-9]\d*/).first().waitFor(TIMEOUT)
  // S14b-AC-05：加一层、保存、刷新后还在；再删掉这层恢复原样
  const before = (await api('/api/v1/str/layout')).data.floors.map((f) => f.code)
  let n = before.length + 1
  while (before.includes(`${n}F`)) n++
  const added = `${n}F`
  await admin.page.getByText('新增楼层').click(TIMEOUT)
  await admin.page.getByPlaceholder(`${added} 的名称`).fill('冒烟层')
  await admin.page.getByText('保存地图').click(TIMEOUT)
  await admin.page.getByText('地图已保存').first().waitFor(TIMEOUT)
  assert.deepEqual((await api('/api/v1/gam/floor')).data.floors.map((f) => f.code), [...before, added])
  await admin.page.reload()
  await admin.page.getByText('地图编辑器', { exact: true }).click(TIMEOUT)
  await admin.page.getByText(`${added} 冒烟层`).click(TIMEOUT)
  await admin.page.getByText('删除本层').click(TIMEOUT)
  await admin.page.locator('.t-popconfirm').getByText('确定').click(TIMEOUT)
  await admin.page.getByText('保存地图').click(TIMEOUT)
  await admin.page.getByText('地图已保存').first().waitFor(TIMEOUT)
  assert.deepEqual((await api('/api/v1/str/layout')).data.floors.map((f) => f.code), before)
  await admin.page.goto(`${BASE}/admin/audit`)
  await admin.page.locator('.app-content .t-card__title', { hasText: '审计' }).first().waitFor(TIMEOUT)
  const res = admin.page.waitForResponse((r) => r.url().includes('/api/v1/plt/audit/export'), TIMEOUT)
  await admin.page.getByText('导出 CSV').first().click(TIMEOUT)
  const r = await res
  assert.equal(r.status(), 200)
  const csv = await r.text()
  assert.ok(csv.includes('时间,动作') && csv.includes('str.layout.save'))
  await admin.page.goto(`${BASE}/admin/system`)
  await admin.page.getByText('系统状态').first().waitFor(TIMEOUT)
  await admin.page.getByText('gam.wishlist.remind').first().waitFor(TIMEOUT)
  assert.deepEqual(admin.errors, [])
  await admin.close()
})

test('租借：店长接口租出 → 顾客"我的租借"看到 → 店员 S-15 归还验收 → 库存回到在架', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  // 用一个专门的顾客，避免受其他用例留下的欠款、未结束租借影响
  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:smoke-renter' } })).data.token
  const copy = (await api('/api/v1/gam/copies?status=ON_SHELF&limit=1', { token: mgr })).data[0]
  assert.ok(copy, '需要一盒在架库存')
  const idCode = (await api('/api/v1/iam/me/identity-code', { method: 'POST', token: cust })).data.text
  const rent = await api('/api/v1/gam/rentals', { method: 'POST', token: mgr, body: { copy_id: copy.id, identity_code: idCode, days: 2 } })
  assert.equal(rent.status, 201, JSON.stringify(rent.data))
  assert.equal(rent.data.status, 'ACTIVE')
  assert.equal((await api(`/api/v1/gam/copies/${copy.id}`, { token: mgr })).data.status, 'RENTED')
  const mine = (await api('/api/v1/gam/me/rentals', { token: cust })).data
  assert.ok(mine.some((r) => r.id === rent.data.id))

  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  await staff.page.waitForURL(/S01Tables/, TIMEOUT)
  await staff.page.goto(`${BASE}/m/#/staff/S15Rentals/index?copy=${copy.id}`)
  await staff.page.reload()
  await staff.page.getByText(`${copy.title_name}（${copy.code}） · 租借中`).first().waitFor(TIMEOUT)
  await staff.page.getByText('归还验收', { exact: true }).first().click(TIMEOUT)
  await staff.page.getByText(/租 1 天，租金/).first().waitFor(TIMEOUT)
  await staff.page.getByText('确认', { exact: true }).last().click(TIMEOUT)
  await staff.page.getByText('确定').last().click(TIMEOUT)
  await staff.page.getByText(`${copy.title_name}（${copy.code}） · 已归还`).first().waitFor(TIMEOUT)
  assert.equal((await api(`/api/v1/gam/copies/${copy.id}`, { token: mgr })).data.status, 'ON_SHELF')
  assert.deepEqual(staff.errors, [])
  await staff.close()
})

test('获客渠道：店长建渠道 → /c/<编号> 打开小程序并记下渠道 → 新用户登录记来源 → 后台 M-02 运营、渠道分页', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const code = `smoke-${randomUUID().slice(0, 8)}`
  const ch = await api('/api/v1/dat/channels', { method: 'POST', token: mgr, body: { code, name: '冒烟渠道' } })
  assert.equal(ch.status, 201, JSON.stringify(ch.data))
  assert.ok(ch.data.url.endsWith(`/c/${code}`))

  const c = await newPage()
  await c.page.goto(`${BASE}/c/${code}`)
  await c.page.locator('.home__ask').first().waitFor(TIMEOUT)
  const saved = await c.page.evaluate(() => localStorage.getItem('acq.channel'))
  assert.ok(saved && saved.includes(code), `本地应记下渠道编号：${saved}`)
  assert.deepEqual(c.errors, [])
  await c.close()

  // 模拟登录在 H5 里只能选演示身份（都是老用户），新用户走接口
  const who = await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: `mock:${code}-user`, channel: code } })
  assert.equal(who.status, 200)
  const day = new Date(Date.now() + 8 * 3600_000).toISOString().slice(0, 10)
  const prev = new Date(Date.now() - 16 * 3600_000).toISOString().slice(0, 10)
  let row
  for (let i = 0; i < 20 && !(row && row.new_users === 1); i++) {
    const rep = await api(`/api/v1/dat/channel-report?start=${prev}&end=${day}`, { token: mgr })
    assert.equal(rep.status, 200, JSON.stringify(rep.data))
    row = rep.data.rows.find((r) => r.code === code)
    if (!(row && row.new_users === 1)) await new Promise((r) => setTimeout(r, 500)) // 来源由事件订阅者异步记录
  }
  assert.equal(row?.new_users, 1, JSON.stringify(row))

  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/analytics`)
  for (const text of ['未满足需求率', '成团率', '当前逾期']) await admin.page.getByText(text).first().waitFor(TIMEOUT)
  await admin.page.getByText('渠道', { exact: true }).first().click(TIMEOUT)
  await admin.page.getByText('冒烟渠道').first().waitFor(TIMEOUT)
  await admin.page.getByText(/新用户共 \d+ 个/).first().waitFor(TIMEOUT)
  assert.deepEqual(admin.errors, [])
  await admin.close()
})

test('会员分群与自动化：店长建规则 → 手动刷新 → M-07 分群名单、自动化分页', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const rule = await api('/api/v1/mbr/automation-rules', { method: 'POST', token: mgr, body: { name: '冒烟唤醒', stage: 'DORMANT', message: '好久不见' } })
  assert.equal(rule.status, 201, JSON.stringify(rule.data))
  const ref = await api('/api/v1/mbr/segments/refresh', { method: 'POST', token: mgr })
  assert.equal(ref.status, 200, JSON.stringify(ref.data))
  assert.ok(ref.data.total >= 1)
  const staff = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-staff' } })).data.token
  assert.equal((await api('/api/v1/mbr/segments/users', { token: staff })).status, 403)

  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/members`)
  await admin.page.getByText('分群', { exact: true }).first().click(TIMEOUT)
  for (const text of ['生命周期', 'RFM 分组', /最近刷新：/]) await admin.page.getByText(text).first().waitFor(TIMEOUT)
  await admin.page.getByText('自动化', { exact: true }).first().click(TIMEOUT)
  await admin.page.getByText('冒烟唤醒').first().waitFor(TIMEOUT)
  assert.deepEqual(admin.errors, [])
  await admin.close()
})

test('对局记录与配件检查：顾客记一局 → C-18；手动发起检查 → 店员 S-16 完成；M-06 配件检查设置', async () => {
  const cust = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-customer' } })).data.token
  const title = (await api('/api/v1/gam/titles?limit=1', { token: cust })).data[0]
  const m = await api('/api/v1/gam/me/matches', { method: 'POST', token: cust, body: { title_id: title.id, players: 3, result: 'WIN' } })
  assert.equal(m.status, 201, JSON.stringify(m.data))
  const c = await newPage()
  await miniappLogin(c.page, '演示顾客')
  await c.page.locator('.home__status').first().waitFor(TIMEOUT)
  await c.page.goto(`${BASE}/m/#/customer/C18Matches/index`)
  await c.page.getByText('仅作参考', { exact: false }).first().waitFor(TIMEOUT)
  await c.page.getByText(title.name).first().waitFor(TIMEOUT)
  assert.deepEqual(c.errors, [])
  await c.close()

  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const copy = (await api('/api/v1/gam/copies?status=ON_SHELF&limit=1', { token: mgr })).data[0]
  let task = await api(`/api/v1/gam/copies/${copy.id}/inspections`, { method: 'POST', token: mgr })
  if (task.status === 409) task = { data: (await api(`/api/v1/gam/inspections?copy_id=${copy.id}`, { token: mgr })).data[0] }
  else assert.equal(task.status, 201, JSON.stringify(task.data))

  const staff = await newPage()
  await miniappLogin(staff.page, '演示店员')
  await staff.page.waitForURL(/S01Tables/, TIMEOUT)
  await staff.page.goto(`${BASE}/m/#/staff/S16Inspections/index?id=${task.data.id}`)
  await staff.page.reload()
  await staff.page.locator('.s16__code', { hasText: copy.code.split('-').pop() }).first().waitFor(TIMEOUT)
  await staff.page.getByText('完成检查', { exact: true }).first().click(TIMEOUT)
  let done = []
  for (let i = 0; i < 30 && !done.length; i++) {
    done = (await api(`/api/v1/gam/inspections?status=DONE&copy_id=${copy.id}`, { token: mgr })).data
    if (!done.length) await new Promise((r) => setTimeout(r, 500))
  }
  assert.equal(done[0]?.result, 'OK')
  assert.equal((await api(`/api/v1/gam/copies/${copy.id}`, { token: mgr })).data.status, 'ON_SHELF')
  assert.deepEqual(staff.errors, [])
  await staff.close()

  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/rules`)
  await admin.page.getByText('配件检查', { exact: true }).first().click(TIMEOUT)
  await admin.page.getByText('每使用多少次检查').first().waitFor(TIMEOUT)
  assert.deepEqual(admin.errors, [])
  await admin.close()
})

test('外部数据：店长导入天气、建校历 → M-02 外部因素与经营预测、M-06 校历', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const day = new Date(Date.now() + 8 * 3600_000 - 86400_000).toISOString().slice(0, 10)
  const imp = await api('/api/v1/dat/weather/import', { method: 'POST', token: mgr, body: { csv: `日期,天气,最高,最低,降水\n${day},雨,9,4,是\n` } })
  assert.equal(imp.status, 200, JSON.stringify(imp.data))
  const sp = await api('/api/v1/dat/school-periods', { method: 'POST', token: mgr, body: { name: '冒烟学期', kind: 'TERM', start_day: day, end_day: day } })
  assert.ok([201, 409].includes(sp.status), JSON.stringify(sp.data))
  // 409：同类时段已有（例如导入过种子数据的学期），就核对已有的那一条
  let periodName = '冒烟学期'
  if (sp.status === 409) {
    const list = (await api('/api/v1/dat/school-periods', { token: mgr })).data
    periodName = list.find((p) => p.kind === 'TERM' && p.start_day <= day && day <= p.end_day).name
  }
  const staff = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-staff' } })).data.token
  assert.equal((await api(`/api/v1/dat/external-report?start=${day}&end=${day}`, { token: staff })).status, 403)

  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/analytics`)
  await admin.page.getByText('外部因素', { exact: true }).first().click(TIMEOUT)
  await admin.page.getByText(/天气覆盖/).first().waitFor(TIMEOUT)
  await admin.page.getByText(/雨 4~9℃/).first().waitFor(TIMEOUT)
  // S15 经营预测分页（DAT-10）：接口实时计算，页面给出回看说明和预测表
  await admin.page.getByText('经营预测', { exact: true }).first().click(TIMEOUT)
  await admin.page.getByText(/回看 \d+ 周/).first().waitFor(TIMEOUT)
  await admin.page.getByText('预测参数').first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/rules`)
  await admin.page.getByText('校历', { exact: true }).first().click(TIMEOUT)
  await admin.page.getByText(periodName).first().waitFor(TIMEOUT)
  assert.deepEqual(admin.errors, [])
  await admin.close()
})

test('S50-AC-10 IoT 影子模式：店长登记设备、区域、端口 → 模拟网关上报 → 标签推断 → 后台 M-14 设备', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const suffix = randomUUID().slice(0, 6).toUpperCase()
  const made = await api('/api/v1/iot/devices', { method: 'POST', token: mgr, body: { code: `DEV-S${suffix}`, name: '冒烟读写器' } })
  assert.equal(made.status, 201, JSON.stringify(made.data))
  const table = (await api('/api/v1/str/tables', { token: mgr })).data[0]
  const zone = await api('/api/v1/iot/zones', { method: 'POST', token: mgr, body: { code: `Z-S${suffix}`, name: '冒烟区域', kind: 'TABLE', table_id: table.id } })
  assert.equal(zone.status, 201, JSON.stringify(zone.data))
  const ports = await api(`/api/v1/iot/devices/${made.data.device.id}/ports`, { method: 'PUT', token: mgr, body: { ports: [{ port: 1, zone_id: zone.data.id }], version: made.data.device.version } })
  assert.equal(ports.status, 200, JSON.stringify(ports.data))
  const copy = (await api('/api/v1/gam/copies?status=ON_SHELF&limit=1', { token: mgr })).data[0]
  const epc = `E2801170000${suffix}0000000`.replace(/[^0-9A-F]/g, '0').slice(0, 24)
  assert.equal((await api(`/api/v1/gam/copies/${copy.id}/tags`, { method: 'POST', token: mgr, body: { kind: 'UHF', epc } })).status, 201)

  const key = { 'X-Device-Key': made.data.key }
  const now = Date.now()
  const observations = [0, 1, 2, 3].map((i) => ({ port: 1, epc, rssi: -50, read_at: new Date(now - i * 200).toISOString() }))
  const batch = { batch_id: `smoke-${suffix}`, observations }
  const first = await api('/api/v1/iot/ingest', { method: 'POST', body: batch, extra: key })
  assert.equal(first.status, 200, JSON.stringify(first.data))
  assert.equal(first.data.accepted, 4)
  assert.equal((await api('/api/v1/iot/ingest', { method: 'POST', body: batch, extra: key })).data.replay, true)
  assert.equal((await api('/api/v1/iot/heartbeat', { method: 'POST', extra: { 'X-Device-Key': 'dk_wrong' } })).status, 401)
  const tags = (await api('/api/v1/iot/tags', { token: mgr })).data
  assert.equal(tags.find((t) => t.epc === epc)?.state, 'CANDIDATE')

  const admin = await newPage()
  await admin.page.goto(`${BASE}/admin/`)
  await admin.page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await admin.page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await admin.page.goto(`${BASE}/admin/devices`)
  await admin.page.getByText(`DEV-S${suffix}`).first().waitFor(TIMEOUT)
  await admin.page.getByText('标签', { exact: true }).first().click(TIMEOUT)
  await admin.page.getByText(epc).first().waitFor(TIMEOUT)
  await admin.page.getByText('设置', { exact: true }).first().click(TIMEOUT)
  await admin.page.getByText('候选稳定多久确认').first().waitFor(TIMEOUT)
  assert.deepEqual(admin.errors, [])
  await admin.close()
})

test('门店助手（S27a、S50-AC-10）：一句话问两件事，模拟模型依次查营业时间和空桌，显示两张卡片和一段回答', async () => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const rul = (await api('/api/v1/rul/settings', { token: mgr })).data
  const agt = (await api('/api/v1/agt/settings', { token: mgr })).data
  const { page, errors, close } = await newPage()
  try {
    assert.equal((await api('/api/v1/rul/settings', { method: 'PUT', token: mgr, body: { ...rul, enabled: true } })).status, 200)
    assert.equal((await api('/api/v1/agt/settings', { method: 'PUT', token: mgr, body: { ...agt, visitor_free_form: true } })).status, 200)
    await miniappLogin(page, '演示顾客')
    await page.locator('.home__status').first().waitFor(TIMEOUT)
    await page.goto(`${BASE}/m/#/customer/C23Rules/index`)
    await page.locator('.rules__input textarea').fill('几点关门，有空桌吗')
    await page.locator('.rules__send').click(TIMEOUT)
    await page.getByText('以上是查询结果（模拟模型）').first().waitFor(TIMEOUT)
    await page.getByText(/有 \d+ 张空桌|暂时没有空桌/).first().waitFor(TIMEOUT)
    assert.equal(await page.locator('.agent__card').count(), 2)
    const runs = (await api('/api/v1/agt/runs', { token: mgr })).data
    assert.ok(runs.rows.some((r) => r.route === 'AGENT' && r.tools.includes('free_tables')), '运行记录里有这一轮')
    assert.deepEqual(errors, [])
  } finally {
    await close()
    await api('/api/v1/agt/settings', { method: 'PUT', token: mgr, body: agt })
    await api('/api/v1/rul/settings', { method: 'PUT', token: mgr, body: rul })
  }
})

test('S50-AC-04 支付结果断网恢复、部分支付、超时重查、失败与多收互斥，始终只查原支付', async (t) => {
  const { page, errors, close } = await newPage()
  t.after(close)
  await miniappLogin(page, '演示顾客')
  await page.locator('.home__status').first().waitFor(TIMEOUT)
  const methods = []
  const payment = { status: 'CONFIRMED', order_status: 'PAID', amount_fen: 3500, order_code: 'S52-DEMO', channel: 'WECHAT' }
  for (const [scenario, result, expected] of [
    ['recover', payment, '已付清，欢迎下次再来'],
    ['partial', { ...payment, order_status: 'QUOTED' }, '订单还有未付金额'],
    ['overpaid', { ...payment, overpaid: true, order_status: 'QUOTED' }, '此订单曾多收款'],
    ['failed', { ...payment, status: 'FAILED' }, '这笔支付没有完成'],
    ['timeout', { ...payment, status: 'INITIATED' }, '支付结果尚未确认']
  ]) {
    let tries = 0
    const id = randomUUID()
    await page.route(`**/api/v1/txn/payments/${id}`, (route) => {
      methods.push(route.request().method())
      tries++
      if (scenario === 'recover' && tries === 1) return route.abort()
      const current = scenario === 'timeout' && tries > 1 ? payment : result
      return route.fulfill({ json: { ...current, payment_id: id, server_time: new Date().toISOString(), expires_at: new Date(Date.now() - 120000).toISOString() } })
    })
    await page.goto(`${BASE}/m/#/customer/C08PayResult/index?payment=${id}&code=demo`)
    if (scenario === 'recover') await page.getByText('网络不可用，请稍后重试').first().waitFor(TIMEOUT)
    await page.getByText(expected).first().waitFor(TIMEOUT)
    assert.equal(await page.getByText('网络不可用，请稍后重试').count(), 0)
    if (scenario === 'overpaid') assert.equal(await page.getByText('订单还有未付金额').count(), 0)
    // S52-AC-06：每种结果都能看到订单号和支付方式
    await page.locator('.c08__info:visible', { hasText: 'S52-DEMO' }).filter({ hasText: '微信支付' }).waitFor(TIMEOUT)
    if (scenario === 'timeout') {
      assert.equal(await page.getByText('返回订单').count(), 0)
      await page.getByText('查询原支付', { exact: true }).click(TIMEOUT)
      await page.getByText('已付清，欢迎下次再来').first().waitFor(TIMEOUT)
    }
    assert.equal(tries, ['timeout', 'recover'].includes(scenario) ? 2 : 1)
    await page.getByText('回到首页').first().click(TIMEOUT)
    await page.locator('.home__status:visible').first().waitFor(TIMEOUT)
  }
  assert.deepEqual(methods, Array(7).fill('GET'))
  assert.deepEqual(errors, [])
})

test('S52-AC-05 首页待处理列出多收待退的订单，不和异常重复，点开是订单详情；读不出来时写明', async (t) => {
  const { page, errors, close } = await newPage()
  t.after(close)
  const id = randomUUID()
  const now = new Date().toISOString()
  const order = {
    id, code: 'S52-OVER', pay_code: 'x', status: 'PAID', source_type: 'CHECKOUT', business_day: now.slice(0, 10), created_at: now,
    subtotal_fen: 3000, adjust_fen: 0, total_fen: 3000, paid_fen: 5500, refunded_fen: 0,
    overpaid: true, overpayment_pending_fen: 2500, overpay_state: null, lines: [], payments: [], refunds: [], vouchers: []
  }
  const exc = (type, order_id, opened_at = now) => ({ id: randomUUID(), type, status: 'OPEN', ref_type: 'PAYMENT', ref_id: randomUUID(), table_id: null, table_code: null, amount_fen: 5500, detail: { order_id }, opened_at, closed_at: null, close_reason: null, closed_by_name: null })
  let fail = false
  await page.route('**/api/v1/txn/orders?*', (r) => (fail ? r.fulfill({ status: 500, json: {} }) : r.fulfill({ json: r.request().url().includes('overpay_pending=true') ? [order] : [] })))
  await page.route(`**/api/v1/txn/orders/${id}`, (r) => r.fulfill({ json: order }))
  await page.route('**/api/v1/ops/exceptions?*', (r) => r.fulfill({ json: [exc('PAID_ON_VOID', id), exc('PAID_ON_VOID', randomUUID()), exc('PAID_ON_VOID', randomUUID(), new Date(Date.now() - 600000).toISOString())] }))
  await page.route('**/api/v1/ops/tickets?*', (r) => r.fulfill({ json: [] }))
  await page.goto(`${BASE}/admin/`)
  await page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  const kpi = page.locator('.m01-kpi', { hasText: '待处理' })
  await kpi.filter({ hasText: '异常 2 · 工单 0 · 多收 1' }).waitFor(TIMEOUT)
  assert.equal(await kpi.locator('.m01-kpi__value').innerText(), '3')
  const row = page.locator('.m01-pending__row')
  // 刚出现的异常不说已退清：订单列表可能还没读到
  assert.equal(await row.filter({ hasText: '作废后到账' }).count(), 2)
  assert.equal(await row.filter({ hasText: '作废后到账' }).filter({ hasText: '多收已退清，请关闭这条异常' }).count(), 1)
  await row.filter({ hasText: 'S52-OVER' }).filter({ hasText: '¥25.00' }).click(TIMEOUT)
  await page.locator('.t-drawer:visible').getByText(/多收待退.*25\.00/).first().waitFor(TIMEOUT)
  fail = true
  await page.reload()
  await page.getByText(/多收的订单没有读出来/).waitFor(TIMEOUT)
  await kpi.filter({ hasText: '多收 没读出来' }).waitFor(TIMEOUT)
  assert.equal(await kpi.locator('.m01-kpi__value').innerText(), '—')
  assert.deepEqual(errors.filter((e) => !/500/.test(String(e))), [])
})

test('S50-AC-01 店长能从待支付的多收订单打开原路退款，退清后不再提示待退', async (t) => {
  const { page, errors, close } = await newPage()
  t.after(close)
  await page.goto(`${BASE}/admin/`)
  await page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  const id = randomUUID()
  const now = new Date().toISOString()
  const order = {
    id, code: 'S50-DEMO', status: 'QUOTED', source_type: 'TOPUP', business_day: now.slice(0, 10), created_at: now,
    subtotal_fen: 30000, adjust_fen: 0, total_fen: 30000, paid_fen: 40000, refunded_fen: 0,
    overpaid: true, overpayment_pending_fen: 40000, overpay_state: 'PENDING', lines: [], payments: [], refunds: [], vouchers: []
  }
  await page.route('**/api/v1/txn/orders?*', (r) => r.fulfill({ json: [order] }))
  await page.route(`**/api/v1/txn/orders/${id}`, (r) => r.fulfill({ json: order }))
  await page.route(`**/api/v1/txn/orders/${id}/refund-options`, (r) => r.fulfill({ json: {
    order_id: id, source_type: 'TOPUP', options: [{
      payment_id: randomUUID(), channel: 'CASH', paid_fen: 10000, refundable_fen: 10000, suggested_fen: 10000,
      full_only: true, offline_only: false, note: '充值未入账，请逐笔原路全退后重新充值'
    }]
  } }))
  const open = async () => {
    await page.goto(`${BASE}/admin/finance`)
    await page.locator('tr', { hasText: order.code }).first().click(TIMEOUT)
    await page.locator('.t-drawer:visible').getByText(order.code, { exact: true }).first().waitFor(TIMEOUT)
  }
  const drawer = page.locator('.t-drawer:visible')
  const refund = drawer.getByRole('button', { name: '退款', exact: true })
  await open()
  await drawer.locator('.detail-pill').filter({ hasText: /多收待退.*400\.00/ }).waitFor(TIMEOUT)
  await refund.click(TIMEOUT)
  const dialog = page.locator('.t-dialog:visible')
  await dialog.getByText(/充值未入账/).waitFor(TIMEOUT)
  assert.equal(await dialog.locator('input:disabled').count() > 0, true)
  await drawer.locator('.detail-head__title').filter({ hasText: /多收待退$/ }).waitFor(TIMEOUT)
  await refund.waitFor(TIMEOUT)
  order.refunded_fen = 40000
  order.overpayment_pending_fen = 0
  order.overpay_state = 'REFUNDED'
  await open()
  await drawer.locator('.detail-head__title').filter({ hasText: /已退款$/ }).waitFor(TIMEOUT)
  assert.equal(await refund.count(), 0)
  assert.equal(await drawer.getByText(/多收待退/).count(), 0)
  assert.deepEqual(errors, [])
})

test('S50-AC-03、S50-AC-08 桌况显示真实绑定人数，追加默认一人，打开登记不加人', async (t) => {
  const mgr = (await api('/api/v1/iam/auth/wechat-login', { method: 'POST', body: { code: 'mock:demo-manager' } })).data.token
  const table = await freeTable(mgr)
  const reg = await api(`/api/v1/ses/tables/${table.table_id}/players`, { method: 'POST', token: mgr, body: { count: 1, identity_codes: [] } })
  const seat = reg.data.seats[0]
  t.after(async () => {
    await api('/api/v1/ses/seats/remove', { method: 'POST', token: mgr, body: { seat_ids: [seat.id], reason: '冒烟测试' } })
  })
  const { page, close, errors } = await newPage()
  t.after(close)
  await page.setViewportSize({ width: 390, height: 844 })
  await miniappLogin(page, '演示店员')
  const card = await staffTable(page, table.table_id)
  for (const selector of ['.seat', '.board-table__plus']) {
    const target = card.locator(selector)
    // 路由切换时桌卡节点先挂载，等布局稳定且能收到点击，再量实际触控区。
    await target.click({ ...TIMEOUT, trial: true })
    const rect = await target.boundingBox()
    assert.ok(rect, selector)
    assert.ok(rect.width >= 44 && rect.height >= 44)
  }
  await card.locator('.board-table__code').click(TIMEOUT)
  await page.getByText('1 人（已绑定 0，未绑定 1）').first().waitFor(TIMEOUT)
  await page.locator('.s01-sheet__grid').getByText('多人登记', { exact: true }).click(TIMEOUT)
  await page.getByText('在桌 1 人，新增 1 人').first().waitFor(TIMEOUT)
  await page.locator('.s02 .stepper__btn--plus').click(TIMEOUT)
  await page.getByText('在桌 1 人，新增 2 人').first().waitFor(TIMEOUT)
  const current = (await api('/api/v1/ses/board', { token: mgr })).data.tables.find((x) => x.table_id === table.table_id)
  assert.deepEqual(current.seats.map((s) => s.id), [seat.id])
  assert.deepEqual(errors, [])
})

test('S50-AC-08 桌游库区分读取失败、没有库存和没有推荐，重试后可看到在架桌游', async (t) => {
  const { page, errors, close } = await newPage()
  t.after(close)
  const home = { showcase: { items: [] }, upcoming: [], new_arrivals: [], total_titles: 1, total_available: 0, available_titles: [] }
  let failed = true
  await page.route('**/api/v1/gam/library-home', (route) => failed ? route.abort() : route.fulfill({ json: home }))
  await page.goto(`${BASE}/m/#/customer/C02Games/index`)
  const retry = page.locator('.c02').getByText('重试', { exact: true })
  await retry.waitFor(TIMEOUT)
  assert.equal(await page.getByText('暂时没有在架').count(), 0)
  failed = false
  await retry.click(TIMEOUT)
  await page.getByText('暂时没有在架').waitFor(TIMEOUT)
  assert.equal(await retry.count(), 0)
  home.total_available = 1
  home.available_titles.push({ id: randomUUID(), name: '在架测试', min_players: 2, max_players: 4, difficulty: 2, duration_min: 45, available_count: 1 })
  await page.reload()
  const game = page.locator('#c02-show .c02-mini')
  await game.getByText('在架测试').waitFor(TIMEOUT)
  assert.match(await game.innerText(), /2~4 人 · 45 分钟/)
  assert.equal(await page.getByText('暂时没有在架').count(), 0)
  await page.getByText('全部 1 款 ›').click(TIMEOUT)
  await page.waitForURL(/C19/, TIMEOUT)
  assert.deepEqual(errors, [])
})

test('S54-AC-05、06 全部桌游：大类、机制和筛选弹层，款数跟着变，选项不换行', async (t) => {
  const { page, errors, close } = await newPage()
  t.after(close)
  const term = (id, kind) => ({ id, name: id, kind, active: true, sort: 0 })
  const game = (name, category_ids, mechanics, o = {}) => ({ id: randomUUID(), name, kind: 'BASE', category_ids, mechanics, min_players: 2, max_players: 8, skip_players: [], best_players: [], difficulty: 1, duration_min: 20, available_count: 1, ...o })
  await page.route('**/api/v1/gam/vocabulary', (r) => r.fulfill({ json: [term('聚会', 'CATEGORY'), term('德式', 'CATEGORY'), term('战棋', 'CATEGORY'), term('记忆', 'MECHANIC'), term('推理', 'MECHANIC')] }))
  await page.route('**/api/v1/gam/titles*', (r) => r.fulfill({ json: [game('记忆甲', ['聚会'], ['记忆']), game('推理乙', ['聚会'], ['推理'], { max_players: 4 }), game('德式丙', ['德式'], [], { difficulty: 4, duration_min: 120 })] }))
  await page.goto(`${BASE}/m/#/customer/C19AllGames/index`)
  const names = page.locator('.c19 .game-item__name')
  await page.locator('.c19-tab', { hasText: '聚会' }).click(TIMEOUT)
  assert.equal(await page.locator('.c19-tab', { hasText: '战棋' }).count(), 0)
  assert.deepEqual(await names.allInnerTexts(), ['记忆甲', '推理乙'])
  await page.locator('.c19-sub', { hasText: '推理 1' }).click(TIMEOUT)
  assert.deepEqual(await names.allInnerTexts(), ['推理乙'])
  await page.locator('.c19__filter').click(TIMEOUT)
  const opts = page.locator('.c19-opt')
  await opts.filter({ hasText: '8 人' }).click(TIMEOUT)
  await page.getByText('查看 0 款').waitFor(TIMEOUT)
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 800 })
    // 改窗口宽度后根字号要等 resize 处理完才更新，等布局稳定再判断；真的换行会一直等到超时
    await page.waitForFunction(() => {
      const els = [...document.querySelectorAll('.c19-opt')]
      return els.length > 0 && els.every((e) => e.scrollWidth <= e.clientWidth && e.offsetHeight <= 40)
    }, null, TIMEOUT)
  }
  await page.locator('.c19-sheet').getByText('4 人', { exact: true }).click(TIMEOUT)
  await page.getByText('查看 1 款').click(TIMEOUT)
  await page.locator('.c19__applied').getByText('4 人').click(TIMEOUT)
  assert.equal(await page.locator('.c19__applied').count(), 0)
  assert.deepEqual(errors, [])
})

test('S54-AC-04 桌游库首页三段都横向滑动，没有分类段', async (t) => {
  const { page, errors, close } = await newPage()
  t.after(close)
  await page.setViewportSize({ width: 390, height: 844 })
  const games = (n, o) => Array.from({ length: 4 }, (_, i) => ({ id: randomUUID(), name: `${n}${i}`, kind: 'BASE', category_ids: [], min_players: 2, max_players: 4, skip_players: [], difficulty: 2, duration_min: 45, available_count: 1, ...o }))
  const items = games('热门').map((title) => ({ title, plays: 3, wishers: 0, pinned: false }))
  await page.route('**/api/v1/gam/library-home', (r) => r.fulfill({ json: { upcoming: games('即将', { arrival_status: 'IN_TRANSIT' }), new_arrivals: games('新到', { arrived_on: '2026-12-28' }), showcase: { strategy: 'PLAYS', window_days: 30, items }, available_titles: [], total_titles: 12, total_available: 12 } }))
  await page.goto(`${BASE}/m/#/customer/C02Games/index`)
  await page.locator('#c02-show .c02-mini').first().waitFor(TIMEOUT)
  assert.deepEqual(await page.locator('.c02-sec__title').allInnerTexts(), ['即将到店', '最新到店', '热门桌游'])
  assert.deepEqual(await page.locator('.c02-row').evaluateAll((els) => els.map((e) => e.scrollWidth > e.clientWidth)), [true, true, true])
  assert.deepEqual(errors, [])
})

test('S54-AC-07 后台词表：载入默认分类，新增大类', async (t) => {
  const { page, errors, close } = await newPage()
  t.after(close)
  await page.goto(`${BASE}/admin/`)
  await page.getByText('模拟扫码并确认').first().click(TIMEOUT)
  await page.locator('.app-content .t-card__title', { hasText: '店铺状况' }).first().waitFor(TIMEOUT)
  await page.goto(`${BASE}/admin/games`)
  await page.locator('.t-tabs__nav-item', { hasText: '词表' }).click(TIMEOUT)
  await page.getByText('载入默认分类', { exact: true }).click(TIMEOUT)
  await page.getByText(/补了 \d+ 个大类和机制，标好 \d+ 款桌游/).waitFor(TIMEOUT)
  await page.locator('.t-space-item', { has: page.locator('h6', { hasText: /^大类$/ }) }).last().locator('xpath=following-sibling::*').getByText('新增', { exact: true }).click(TIMEOUT)
  const name = `冒烟${Date.now() % 1e6}`
  const dialog = page.locator('.t-dialog', { hasText: '新增大类' })
  await dialog.locator('input').first().fill(name)
  await dialog.getByText('确认', { exact: true }).click(TIMEOUT)
  await page.locator('tr', { hasText: name }).getByText('使用中').waitFor(TIMEOUT)
  assert.deepEqual(errors, [])
})

test('规则速查（S53-AC-06）：目录按种类筛选；按名称查，打开讲解和规则书条目，进度不变；没查到时问助手', async () => {
  // 种子数据里没有规则资料，这里模拟规则接口；接口本身由后端用例覆盖
  const ed = '00000000-0000-4000-8000-000000000053'
  const unit = (n, kind, title, stage = 'OPENING') => ({ id: `00000000-0000-4000-8000-0000000005${n}`, stage, kind, title, trigger: null, roles: [], has_example: false, available: true, rev: 'r1', changed: false })
  const units = [unit(10, 'SETUP', '摆放灯塔'), unit(11, 'TURN', '一个回合'), unit(12, 'END', '灯塔集齐就结束')]
  const { page, errors, close } = await newPage()
  await page.route('**/api/v1/rul/basic', (r) => r.fulfill({ json: { assistant_name: '桌游助手', topics: ['GAMES'], shortcuts: [], seated: true, can_ask: true } }))
  await page.route('**/api/v1/rul/games**', (r) =>
    r.fulfill({
      json: { enabled: true, assistant_name: '桌游助手', question_max_chars: 200, default_edition_id: ed, missing: [], games: [{ edition_id: ed, title_id: ed, name: '星港商人', cover_url: null, rulebook_version: '1.0', at_table: true, starters: [], has_lesson: true, has_sheet: false }] }
    })
  )
  await page.route('**/api/v1/rul/lessons/*/path', (r) => r.fulfill({ json: { ready: true, players: 2, counts: [2, 3], best_players: [], max_with_exts: 3, solo: false, exts: [], missing_exts: [], roles: [], units } }))
  await page.route('**/api/v1/rul/lessons/*/units/*', (r) => r.fulfill({ json: { ...units[2], text: '集齐 5 座灯塔的玩家获胜。', example: null, cites: ['规则书第 1 页'], art: [] } }))
  const words = []
  await page.route('**/api/v1/rul/lookup/*', (r) => {
    const { q } = r.request().postDataJSON()
    words.push(q)
    const hit = q === '灯塔'
    return r.fulfill({
      json: {
        need_players: false,
        units: hit ? [{ id: units[2].id, kind: 'END', title: units[2].title, role: null, role_names: [], snippet: '集齐 5 座灯塔的玩家获胜。' }] : [],
        notes: [],
        entries: hit ? [{ label: '规则书第 4 页', title: '灯塔卡', original: 'EN', origin: 'ORIGINAL', segments: [{ text: 'Lighthouse. Draw one card.', marked: false }], notes: [] }] : [],
        more: false
      }
    })
  })
  try {
    await miniappLogin(page, '演示顾客')
    await page.locator('.home__status').first().waitFor(TIMEOUT)
    await page.goto(`${BASE}/m/#/customer/C23Rules/index`)
    await page.locator('.rules__quick-item', { hasText: '规则速查' }).click(TIMEOUT)
    await page.locator('.toc__row').nth(2).waitFor(TIMEOUT)
    await page.locator('.toc__kinds .chip', { hasText: '结束和算分' }).click(TIMEOUT)
    assert.equal(await page.locator('.toc__row').count(), 1)

    await page.locator('.lookup__input input').fill('灯塔')
    await page.locator('.toc__row', { hasText: '灯塔集齐就结束' }).click(TIMEOUT)
    await page.locator('.lookup__body').getByText('规则书第 1 页').waitFor(TIMEOUT)
    await page.getByText('返回查询结果').click(TIMEOUT)
    await page.locator('.toc__row', { hasText: '灯塔卡' }).click(TIMEOUT)
    await page.getByText('Lighthouse. Draw one card.').waitFor(TIMEOUT)
    await page.getByText('英文原文').waitFor(TIMEOUT)
    await page.getByText('返回查询结果').click(TIMEOUT)
    const learned = () => page.evaluate(() => JSON.stringify(Object.entries(localStorage).filter(([k]) => k.includes('rules.learning')).map(([, v]) => v)))
    assert.equal(await learned(), '[]', '还没学时，速查不记进度')
    // 学到第 1 步后再速查：进度不变
    await page.locator('.rules__close').click(TIMEOUT)
    await page.locator('.rules__learn').click(TIMEOUT)
    await page.locator('.lesson__chips .chip', { hasText: '2 人' }).click(TIMEOUT)
    await page.locator('.rules__ops').getByText('开始', { exact: true }).click(TIMEOUT)
    await page.locator('.rules__steps .rules__toc').waitFor(TIMEOUT)
    const before = await learned()
    assert.notEqual(before, '[]')
    await page.locator('.rules__steps .rules__toc').click(TIMEOUT)
    await page.locator('.lookup__input input').fill('灯塔')
    await page.locator('.toc__row', { hasText: '灯塔集齐就结束' }).click(TIMEOUT)
    await page.getByText('返回查询结果').click(TIMEOUT)
    assert.equal(await learned(), before, '速查不改学到第几步')

    await page.locator('.lookup__input input').fill('海怪')
    await page.getByText('没有查到“海怪”').waitFor(TIMEOUT)
    const [req] = await Promise.all([page.waitForRequest('**/api/v1/agt/turn**', TIMEOUT), page.getByText('问助手“海怪”的规则').click(TIMEOUT)])
    assert.equal(req.postDataJSON().text, '“海怪”的规则是什么？')
    assert.deepEqual(words, ['灯塔', '灯塔', '海怪'])
    assert.deepEqual(errors, [])
  } finally {
    await close()
  }
})
