/**
 * node:test 报告器：失败的用例输出 GitHub Actions 的 ::error 注解。
 * 注解可以在公开的 check-run 接口里读到（不需要登录下载日志），便于排查 CI 冒烟失败。
 */
const esc = (s) => String(s).replace(/%/g, '%25').replace(/\r/g, '%0D').replace(/\n/g, '%0A')

export default async function* ghReporter(source) {
  for await (const event of source) {
    if (event.type !== 'test:fail') continue
    const { name, details } = event.data
    const err = details?.error
    const cause = err?.cause ?? err
    const msg = [cause?.message ?? String(cause ?? '未知错误'), cause?.stack?.split('\n').find((l) => l.includes('smoke.test.mjs')) ?? '']
      .join('\n')
      .slice(0, 3000)
    yield `::error title=${esc(name)}::${esc(msg)}\n`
  }
}
