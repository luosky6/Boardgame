import type { Dict } from '@boardgame/i18n'

/**
 * 订单行说明的模板（后端生成的 desc_code + desc_params，services/orderLine.ts 按码取这些键）。
 * 键同时是 tt() 翻译旧订单行（没有说明码）中文原句的模板。后台 order-lines.ts 的同名键译法必须一致。
 */
const dict: Dict = {
  '{{label}} 时长费 {{minutes}} 分钟': [
    { one: '{{label}} time fee, {{minutes}} minute', other: '{{label}} time fee, {{minutes}} minutes', by: 'minutes' },
    '{{label}} 時間料金 {{minutes}}分'
  ],
  '{{label}} 时长费 {{duration}}': ['{{label}} time fee, {{duration}}', '{{label}} 時間料金 {{duration}}'],
  '打折（{{rate}}%）': ['Discount (pay {{rate}}%)', '割引（{{rate}}%支払い）'],
  '抹零|line': ['Rounded off', '端数切り捨て'],
  '免单|line': ['Order waived', '会計免除'],
  '{{label}} 会员优惠（{{plan}}）': ['{{label}} member benefit ({{plan}})', '{{label}} 会員特典（{{plan}}）'],
  '{{label}}会员商品折扣（{{plan}} {{pct}}%）': ['{{label}}Member product discount ({{plan}} {{pct}}%)', '{{label}}会員商品割引（{{plan}} {{pct}}%）'],
  '优惠券（{{name}}）': ['Coupon ({{name}})', 'クーポン（{{name}}）'],
  '取消优惠券（{{name}}）': ['Coupon cancelled ({{name}})', 'クーポン取消（{{name}}）'],
  '取消{{line}}|line': ['Cancelled: {{line}}', '取消：{{line}}'],
  '会员卡：{{plan}}': ['Membership card: {{plan}}', '会員カード：{{plan}}'],
  '储值充值 {{principal}}': ['Stored-value top-up {{principal}}', 'チャージ {{principal}}'],
  '储值充值 {{principal}}（赠送 {{bonus}}）': ['Stored-value top-up {{principal}} (bonus {{bonus}})', 'チャージ {{principal}}（ボーナス {{bonus}}）'],
  '储值支付折扣（{{pct}}%）': ['Stored-value payment discount ({{pct}}%)', 'チャージ残高払い割引（{{pct}}%）'],
  '租金|line': ['Rent', 'レンタル料'],
  逾期费: ['Overdue fee', '延滞料'],
  损坏赔偿: ['Damage compensation', '破損賠償'],
  丢失赔偿: ['Loss compensation', '紛失賠償']
}
export default dict
