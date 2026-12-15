// S22 追加：批量导入校验消息按码 + 参数拼显示文字（三语），列名原样显示。
import assert from 'node:assert/strict'
import test from 'node:test'
import { addDict, setLang } from '@boardgame/i18n'
import terms from '@boardgame/i18n/terms'
import backend from '../src/i18n/locales/backend-text.ts'
import games from '../src/i18n/locales/games.ts'
import importDict from '../src/i18n/locales/import.ts'
import { importIssueText } from '../src/pages/games/importIssue.ts'

addDict(importDict, backend, games, terms)

const at = (lang, issue) => {
  setLang(lang)
  try {
    return importIssueText({ line: 2, ...issue })
  } finally {
    setLang('zh')
  }
}

const cases = [
  [{ code: 'IMPORT_MISSING_COLUMN', message: '缺少列：版本名、语言', params: { cols: ['edition', 'language'] } },
    '缺少列：edition、language', 'Missing columns: edition, language', '列が不足しています：edition、language'],
  [{ code: 'IMPORT_NOT_INTEGER', message: 'x', params: { col: 'Min Players', raw: 'x' } },
    '「Min Players」应为整数，实际为「x」', '"Min Players" must be an integer, got "x"', '「Min Players」は整数で入力してください（現在の値：「x」）'],
  [{ code: 'IMPORT_OUT_OF_RANGE', message: 'x', params: { col: '難易度', lo: 1, hi: 5, v: 9 } },
    '「難易度」应在 1~5 之间，实际为 9', '"難易度" must be between 1 and 5, got 9', '「難易度」は 1～5 の範囲で入力してください（現在の値：9）'],
  [{ code: 'IMPORT_EMPTY', message: 'x', params: { col: 'Title' } }, '「Title」不能为空', '"Title" cannot be empty', '「Title」は必須です'],
  [{ code: 'IMPORT_TOO_LONG', message: 'x', params: { col: 'note', limit: 200 } },
    '「note」超过 200 个字', '"note" is over 200 characters', '「note」が 200 文字を超えています'],
  [{ code: 'IMPORT_PLAYERS_RANGE', message: 'x', params: { min: 'Min', max: 'Max' } },
    '「Min」不能大于「Max」', '"Min" cannot be greater than "Max"', '「Min」は「Max」より大きくできません'],
  [{ code: 'IMPORT_NO_COPY_KEY', message: 'x', params: { copy: 'copy code', box: 'box no' } },
    '没有copy code和box no：重复导入这一行会再建一盒',
    'No "copy code" or "box no": importing this row again creates another copy',
    '「copy code」も「box no」もありません：この行を再度取り込むと新しい箱が作られます']
]

for (const [issue, zh, en, ja] of cases) {
  test(`${issue.code} 三语`, () => {
    assert.equal(at('zh', issue), zh)
    assert.equal(at('en', issue), en)
    assert.equal(at('ja', issue), ja)
  })
}

test('英文单复数：1 行 / 多行', () => {
  assert.equal(at('en', { code: 'IMPORT_TOO_MANY_ROWS', message: 'x', params: { n: 1 } }), 'At most 1 row can be imported at a time')
  assert.equal(at('en', { code: 'IMPORT_TOO_MANY_ROWS', message: 'x', params: { n: 5000 } }), 'At most 5000 rows can be imported at a time')
  assert.equal(at('en', { code: 'IMPORT_TOO_LONG', message: 'x', params: { col: 'c', limit: 1 } }), '"c" is over 1 character')
})

test('没有码时回退为按中文原文翻译', () => {
  assert.equal(at('zh', { message: '「作品名」不能为空' }), '「作品名」不能为空')
  assert.equal(at('en', { message: '「作品名」不能为空' }), '"作品名" cannot be empty')
  assert.equal(at('en', { message: '未登记的句子' }), '未登记的句子')
  assert.equal(at('en', { code: 'IMPORT_UNKNOWN', message: '文件里没有数据行' }), 'The file has no data rows')
})

test('每个码都有三语词条', () => {
  for (const [issue] of cases) assert.notEqual(at('en', issue), at('zh', issue))
})
