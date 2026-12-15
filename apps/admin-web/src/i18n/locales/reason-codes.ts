import type { Dict } from '@boardgame/i18n'

/**
 * 后端「来源说明」的模板（src/reasons.ts 按说明码取这些键）：系统发券的来源。
 * 键同时是 tt() 翻译旧券（没有说明码）和审计里同一句原文的模板。小程序 reason-codes.ts 的同名键译法必须一致。
 */
const dict: Dict = {
  '积分兑换：{{name}}': ['Points redemption: {{name}}', 'ポイント交換：{{name}}'],
  '自动化：{{name}}': ['Automation: {{name}}', '自動化：{{name}}']
}
export default dict
