/**
 * 批量导入页的校验消息译文（后端按码 + 参数返回，见 pages/games/importIssue.ts）。
 * 列名参数（col、cols、min、max、copy、box）是用户上传文件的原表头，原样显示、不翻译。
 * 没有 code 的旧消息仍按中文原文回退到这里的键（tt）。
 */
import type { Dict } from '@boardgame/i18n'

const dict: Dict = {
  '缺少列：{{cols}}': ['Missing columns: {{cols}}', '列が不足しています：{{cols}}'],
  '忽略未知的列：{{cols}}': ['Ignoring unknown columns: {{cols}}', '不明な列は無視します：{{cols}}'],
  '忽略重复的列（只用第一个）：{{cols}}': [
    'Ignoring duplicate columns (the first one is used): {{cols}}',
    '重複した列は無視します（最初の列を使用）：{{cols}}'
  ],
  文件里没有数据行: ['The file has no data rows', 'ファイルにデータ行がありません'],
  '一次最多导入 {{n}} 行': [
    { one: 'At most {{n}} row can be imported at a time', other: 'At most {{n}} rows can be imported at a time' },
    '一度に取り込めるのは最大 {{n}} 行です'
  ],
  '「{{col}}」应为整数，实际为「{{raw}}」': ['"{{col}}" must be an integer, got "{{raw}}"', '「{{col}}」は整数で入力してください（現在の値：「{{raw}}」）'],
  '「{{col}}」应在 {{lo}}~{{hi}} 之间，实际为 {{v}}': ['"{{col}}" must be between {{lo}} and {{hi}}, got {{v}}', '「{{col}}」は {{lo}}～{{hi}} の範囲で入力してください（現在の値：{{v}}）'],
  '「{{col}}」不能为空': ['"{{col}}" cannot be empty', '「{{col}}」は必須です'],
  '「{{col}}」超过 {{limit}} 个字': [
    {
      one: '"{{col}}" is over {{limit}} character',
      other: '"{{col}}" is over {{limit}} characters',
      by: 'limit'
    },
    '「{{col}}」が {{limit}} 文字を超えています'
  ],
  '找不到基础作品「{{name}}」（文件中也没有）': ['Base title "{{name}}" not found (and not in the file)', '基本タイトル「{{name}}」が見つかりません（ファイル内にもありません）'],
  '作品编号 {{code}} 已属于「{{name}}」': ['Title code {{code}} already belongs to "{{name}}"', 'タイトルコード {{code}} は「{{name}}」で使用済みです'],
  '扩展作品编号 {{code}} 格式不对': ['Expansion title code {{code}} has the wrong format', '拡張タイトルコード {{code}} の形式が正しくありません'],
  '作品编号 {{code}} 格式不对，应形如 G0001': ['Title code {{code}} has the wrong format; it should look like G0001', 'タイトルコード {{code}} の形式が正しくありません（例：G0001）'],
  人数下限不能大于上限: ['Minimum players cannot exceed maximum', '最少人数は最大人数より大きくできません'],
  '「{{min}}」不能大于「{{max}}」': ['"{{min}}" cannot be greater than "{{max}}"', '「{{min}}」は「{{max}}」より大きくできません'],
  '「{{col}}」中的「{{word}}」不在词表里（或已停用）': ['"{{word}}" in "{{col}}" is not in the vocabulary (or is disabled)', '「{{col}}」の「{{word}}」は用語リストにありません（または停止中です）'],
  '「{{name}}」的「{{col}}」与前面的行不一致，以第一行为准': ['"{{col}}" of "{{name}}" differs from earlier rows; the first row is used', '「{{name}}」の「{{col}}」が前の行と一致しません。最初の行を採用します'],
  '版本编号 {{code}} 不属于作品「{{name}}」': ['Edition code {{code}} does not belong to title "{{name}}"', '版コード {{code}} はタイトル「{{name}}」のものではありません'],
  '版本编号 {{code}} 格式不对': ['Edition code {{code}} has the wrong format', '版コード {{code}} の形式が正しくありません'],
  '库存编号 {{code}} 与第 {{line}} 行重复': ['Copy code {{code}} duplicates line {{line}}', '在庫コード {{code}} が {{line}} 行目と重複しています'],
  '库存编号 {{code}} 格式不对': ['Copy code {{code}} has the wrong format', '在庫コード {{code}} の形式が正しくありません'],
  '盒序号 {{box}} 与第 {{line}} 行重复': ['Box no. {{box}} duplicates line {{line}}', '箱番号 {{box}} が {{line}} 行目と重複しています'],
  '没有库存编号和盒序号：重复导入这一行会再建一盒': ['No copy code or box no.: importing this row again creates another copy', '在庫コードも箱番号もありません：この行を再度取り込むと新しい箱が作られます'],
  '没有{{copy}}和{{box}}：重复导入这一行会再建一盒': [
    'No "{{copy}}" or "{{box}}": importing this row again creates another copy',
    '「{{copy}}」も「{{box}}」もありません：この行を再度取り込むと新しい箱が作られます'
  ],
  '货架层 {{code}} 不存在': ['Shelf level {{code}} does not exist', '棚の段 {{code}} が存在しません'],
  '{{code}} 是货架，请填写它的某一层': ['{{code}} is a shelf; enter one of its levels', '{{code}} は棚です。その中の段を入力してください'],

  // ---------- 导入页：表头说明与模板 ----------
  '表头也可以用英文或日文，中、英、日可以混用，导入时按列自动识别。英文例：title、edition、language、min players、max players；日文例：タイトル名、版名、言語、最少人数、最大人数。下载对应语言的模板即可。': [
    'Headers can also be in English or Japanese, and the three can be mixed; each column is recognized automatically. English examples: title, edition, language, min players, max players. Japanese headers work too; download the Japanese-header template to see them.',
    'ヘッダーは英語・日本語でも書けます（中国語・英語・日本語の混在も可）。列ごとに自動判別されます。英語の例：title、edition、language、min players、max players。日本語の例：タイトル名、版名、言語、最少人数、最大人数。希望の言語のテンプレートをダウンロードしてください。'
  ],
  下载英文表头模板: ['Download template (English headers)', 'テンプレートをダウンロード（英語ヘッダー）'],
  下载日文表头模板: ['Download template (Japanese headers)', 'テンプレートをダウンロード（日本語ヘッダー）']
}

export default dict
