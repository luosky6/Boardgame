// S1-AC-07（前端部分）：页面直接调用平台接口时 ESLint 必须报错，适配层内允许。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { ESLint } from 'eslint'

const cwd = fileURLToPath(new URL('..', import.meta.url))
const eslint = new ESLint({ cwd })

async function errorsFor(filePath, code) {
  const [result] = await eslint.lintText(code, { filePath })
  return result.messages.filter((m) => m.severity === 2)
}

const VIOLATIONS = {
  'wx 全局调用': 'export function f() { wx.scanCode({}) }\n',
  'Taro 默认导入': "import Taro from '@tarojs/taro'\n\nexport const f = () => Taro.scanCode({})\n",
  'Taro 命名空间导入': "import * as T from '@tarojs/taro'\n\nexport const f = () => T.scanCode({})\n",
  'Taro 平台函数命名导入': "import { scanCode } from '@tarojs/taro'\n\nexport const f = () => scanCode({})\n"
}

for (const [name, code] of Object.entries(VIOLATIONS)) {
  test(`页面里 ${name} 会失败并指出位置`, async () => {
    const errors = await errorsFor('src/customer/C01Home/bad.ts', code)
    assert.ok(errors.length > 0, '应当报错')
    assert.ok(errors.every((e) => e.line >= 1 && e.column >= 1))
    assert.match(errors[0].message, /src\/adapters/)
  })
}

test('页面可以导入生命周期钩子', async () => {
  const errors = await errorsFor('src/customer/C01Home/ok.ts', "import { useLoad } from '@tarojs/taro'\n\nexport const f = useLoad\n")
  assert.deepEqual(errors, [])
})

test('适配层内可以调用平台接口', async () => {
  const errors = await errorsFor('src/adapters/scan/x.ts', "import Taro from '@tarojs/taro'\n\nexport const f = () => Taro.scanCode({})\n")
  assert.deepEqual(errors, [])
})
