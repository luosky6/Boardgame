// S1-AC-01：完整环境（make up）启动后，顾客端 H5、店员端 H5、后台都能打开并显示后端健康状态。
// 用法：BASE_URL=http://localhost:8080 pnpm --filter @boardgame/smoke smoke
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright'

const BASE = process.env.BASE_URL ?? 'http://localhost:8080'
let browser

before(async () => {
  browser = await chromium.launch()
})
after(async () => {
  await browser?.close()
})

test('后端健康检查', async () => {
  for (const path of ['/health', '/ready']) {
    const res = await fetch(BASE + path)
    assert.equal(res.status, 200, path)
  }
})

const PAGES = [
  { name: '顾客端 H5', path: '/m/', title: 'C-01 首页', health: '后端状态：正常' },
  { name: '店员端 H5', path: '/staff', title: 'S-01 桌况', health: '后端状态：正常' },
  { name: '后台', path: '/admin/', title: 'M-01 店铺状况', health: '后端：正常' }
]

for (const p of PAGES) {
  test(`${p.name} 能打开并显示后端健康状态`, async () => {
    const page = await browser.newPage()
    const errors = []
    page.on('pageerror', (e) => errors.push(e.message))
    await page.goto(BASE + p.path)
    await page.getByText(p.title).first().waitFor({ timeout: 15_000 })
    await page.getByText(p.health).first().waitFor({ timeout: 15_000 })
    assert.deepEqual(errors, [])
    await page.close()
  })
}
