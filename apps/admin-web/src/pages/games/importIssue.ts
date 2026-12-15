/**
 * 批量导入校验消息：后端返回消息码 + 参数，这里按码拼显示文字（S22 追加）。
 * 列名类参数（col、cols、min、max、copy、box）是用户上传文件里的原表头，原样显示、不翻译。
 * 没有码的消息（旧数据、前端自己造的）回退到按中文原文翻译。
 */
import { N_, t, tt } from '@boardgame/i18n'

export interface ImportIssueLike {
  line: number
  message: string
  code?: string | null
  params?: Record<string, unknown> | null
}

// 码 -> 中文模板（同时是词典键，见 i18n/locales/import.ts）；占位名与后端 params 的键一致
const TEMPLATES: Record<string, string> = {
  IMPORT_MISSING_COLUMN: N_('缺少列：{{cols}}'),
  IMPORT_UNKNOWN_COLUMN: N_('忽略未知的列：{{cols}}'),
  IMPORT_DUPLICATE_COLUMN: N_('忽略重复的列（只用第一个）：{{cols}}'),
  IMPORT_NO_ROWS: N_('文件里没有数据行'),
  IMPORT_TOO_MANY_ROWS: N_('一次最多导入 {{n}} 行'),
  IMPORT_NOT_INTEGER: N_('「{{col}}」应为整数，实际为「{{raw}}」'),
  IMPORT_OUT_OF_RANGE: N_('「{{col}}」应在 {{lo}}~{{hi}} 之间，实际为 {{v}}'),
  IMPORT_EMPTY: N_('「{{col}}」不能为空'),
  IMPORT_TOO_LONG: N_('「{{col}}」超过 {{limit}} 个字'),
  IMPORT_BASE_NOT_FOUND: N_('找不到基础作品「{{name}}」（文件中也没有）'),
  IMPORT_TITLE_CODE_TAKEN: N_('作品编号 {{code}} 已属于「{{name}}」'),
  IMPORT_EXPANSION_CODE_FORMAT: N_('扩展作品编号 {{code}} 格式不对'),
  IMPORT_TITLE_CODE_FORMAT: N_('作品编号 {{code}} 格式不对，应形如 G0001'),
  IMPORT_PLAYERS_RANGE: N_('「{{min}}」不能大于「{{max}}」'),
  IMPORT_TERM_NOT_FOUND: N_('「{{col}}」中的「{{word}}」不在词表里（或已停用）'),
  IMPORT_ROW_MISMATCH: N_('「{{name}}」的「{{col}}」与前面的行不一致，以第一行为准'),
  IMPORT_EDITION_CODE_OWNER: N_('版本编号 {{code}} 不属于作品「{{name}}」'),
  IMPORT_EDITION_CODE_FORMAT: N_('版本编号 {{code}} 格式不对'),
  IMPORT_COPY_CODE_DUPLICATE: N_('库存编号 {{code}} 与第 {{line}} 行重复'),
  IMPORT_COPY_CODE_FORMAT: N_('库存编号 {{code}} 格式不对'),
  IMPORT_BOX_DUPLICATE: N_('盒序号 {{box}} 与第 {{line}} 行重复'),
  IMPORT_NO_COPY_KEY: N_('没有{{copy}}和{{box}}：重复导入这一行会再建一盒'),
  IMPORT_SHELF_NOT_FOUND: N_('货架层 {{code}} 不存在'),
  IMPORT_SHELF_NOT_LEVEL: N_('{{code}} 是货架，请填写它的某一层')
}

export function importIssueText(issue: ImportIssueLike): string {
  const tpl = issue.code ? TEMPLATES[issue.code] : undefined
  if (!tpl) return tt(issue.message)
  const params: Record<string, string | number> = {}
  for (const [k, v] of Object.entries(issue.params ?? {})) {
    if (Array.isArray(v)) params[k] = v.join(t('、'))
    else if (typeof v === 'string' || typeof v === 'number') params[k] = v
  }
  return t(tpl, params)
}
