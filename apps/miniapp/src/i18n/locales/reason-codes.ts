import type { Dict } from '@boardgame/i18n'

/**
 * 后端「原因 / 提示」的模板（services/reasons.ts 按说明码取这些键）：注销被拦下的原因、在桌登记的提示、
 * 库存状态不能登记在桌。键同时是 tt() 翻译旧数据 / 未编码原文的模板。后台 reason-codes.ts 同名键译法必须一致。
 */
const dict: Dict = {
  '你还是门店员工，请先让店长解除员工身份': ['You are still a staff member. Ask the store manager to remove your staff access first.', 'まだ店舗スタッフとして登録されています。先に店長にスタッフ権限を解除してもらってください。'],
  '你正在计时中，请先到前台结账再注销': ['Your timer is still running. Please check out at the front desk before deleting your account.', 'タイマーが作動中です。先にフロントで会計してからアカウントを削除してください。'],
  '你还有没结清的欠款，请先付清再注销': ['You have an unpaid debt. Please pay it before deleting your account.', '未払いの料金があります。お支払い後にアカウントを削除してください。'],
  '你的储值还有余额，请先用完或到前台退款，再注销': ['You still have a stored-value balance. Use it up or ask the front desk for a refund before deleting your account.', 'チャージ残高が残っています。使い切るか、フロントで返金を受けてからアカウントを削除してください。'],
  '你的会员卡还没到期，请到前台退卡，或到期后再注销': ['Your membership card has not expired. Ask the front desk to refund it, or delete your account after it expires.', '会員カードの有効期限が残っています。フロントで払い戻すか、期限が切れてからアカウントを削除してください。'],
  '你还有没付清的订单，请先付清，或等订单过期后再注销': ['You have an unpaid order. Pay it, or wait until it expires, before deleting your account.', '未払いの注文があります。お支払いいただくか、注文の期限が切れてからアカウントを削除してください。'],
  '你有一笔退款还没完成，完成后才能注销': ['A refund is still being processed. You can delete your account once it is complete.', '返金処理が完了していません。完了後にアカウントを削除できます。'],
  '你的押金还没退回，退回后才能注销': ['Your deposit has not been returned yet. You can delete your account once it is returned.', 'デポジットがまだ返金されていません。返金後にアカウントを削除できます。'],
  '你还有没到店的预约，请先取消预约再注销': ['You have an upcoming reservation. Please cancel it before deleting your account.', 'これからの予約があります。予約をキャンセルしてからアカウントを削除してください。'],
  '你还在拼团里，请先退出或取消拼团再注销': ['You are still in a group game. Please leave or cancel it before deleting your account.', '参加中の募集があります。退出するか募集を取り消してからアカウントを削除してください。'],
  '你租借的桌游还没归还，请先到前台归还再注销': ['You have a rented game that has not been returned. Please return it at the front desk before deleting your account.', 'レンタル中のボードゲームが返却されていません。フロントで返却してからアカウントを削除してください。'],
  '这是《{{base}}》的扩展，本桌还没有登记基础版': ['This is an expansion for “{{base}}”, but the base game is not registered at this table yet.', 'これは「{{base}}」の拡張です。このテーブルにはまだ基本セットが登録されていません。'],
  '这是扩展，本桌还没有登记可以搭配的基础版': ['This is an expansion, but no compatible base game is registered at this table yet.', 'これは拡張です。このテーブルにはまだ組み合わせられる基本セットが登録されていません。'],
  '这盒{{status}}，不能登记在桌': ['This copy cannot be placed at a table (status: {{status}}).', 'この在庫はテーブルに登録できません（状態：{{status}}）。'],
  '这盒{{status}}，不能租出': ['This copy cannot be rented out (status: {{status}}).', 'この在庫はレンタルできません（状態：{{status}}）。']
}
export default dict
