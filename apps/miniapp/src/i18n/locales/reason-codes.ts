import type { Dict } from '@boardgame/i18n'

/**
 * 后端「原因 / 提示」的模板（services/reasons.ts 按说明码取这些键）：注销被拦下的原因、在桌登记的提示、
 * 库存状态不能登记在桌。键同时是 tt() 翻译旧数据 / 未编码原文的模板。后台 reason-codes.ts 同名键译法必须一致。
 */
const dict: Dict = {
  '你还是门店员工，请先让店长解除员工身份': ['You are still a staff member. Ask the store manager to remove your staff access first.', 'まだ店舗スタッフとして登録されています。先に店長にスタッフ権限を解除してもらってください。'],
  '你正在计时中，请先到前台结账再注销': ['Your timer is still running. Please check out at the front desk before deleting your account.', 'タイマーが作動中です。先にフロントで会計してからアカウントを削除してください。'],
  '这是《{{base}}》的扩展，本桌还没有登记基础版': ['This is an expansion for “{{base}}”, but the base game is not registered at this table yet.', 'これは「{{base}}」の拡張です。このテーブルにはまだ基本セットが登録されていません。'],
  '这是扩展，本桌还没有登记可以搭配的基础版': ['This is an expansion, but no compatible base game is registered at this table yet.', 'これは拡張です。このテーブルにはまだ組み合わせられる基本セットが登録されていません。'],
  '这盒{{status}}，不能登记在桌': ['This copy cannot be placed at a table (status: {{status}}).', 'この在庫はテーブルに登録できません（状態：{{status}}）。'],
  '这盒{{status}}，不能租出': ['This copy cannot be rented out (status: {{status}}).', 'この在庫はレンタルできません（状態：{{status}}）。']
}
export default dict
