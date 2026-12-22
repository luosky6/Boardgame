import type { Dict } from '@boardgame/i18n'

/** 门店助手（S27a）：C-23、S-18 的回答卡片和提示 */
const dict: Dict = {
  '维护中': ['Under maintenance', 'メンテナンス中'],
  '待确认': ['Pending', '確認待ち'],
  '这个问题步骤太多，先停在这里。可以换个说法，或者分开问。': [
    'This question took too many steps, so I stopped here. Try rephrasing it or asking one thing at a time.',
    '手順が多すぎるため、ここで止めました。言い方を変えるか、分けて質問してください。'
  ],
  '查询用时太长，先停在这里，请稍后再试。': ['This took too long, so I stopped here. Please try again later.', '時間がかかりすぎたため、ここで止めました。しばらくしてからお試しください。'],
  '今天的助手额度用完了，需要的话请找店员。': ["Today's assistant allowance is used up. Please ask a staff member if needed.", '本日のアシスタント利用枠を使い切りました。必要な場合はスタッフにお声がけください。'],
  '助手暂时出了点问题，请稍后再试，或者找店员。': ['The assistant ran into a problem. Please try again later or ask a staff member.', 'アシスタントに問題が発生しました。しばらくしてから再度お試しいただくか、スタッフにお声がけください。'],
  '文字说明由 AI 生成，卡片内容来自门店数据；请勿输入个人信息': [
    'The text is AI-generated; the cards come from store data. Do not enter personal information.',
    '文章はAIによるもので、カードの内容は店舗のデータです。個人情報は入力しないでください。'
  ],
  '规则回答': ['Rules answer', 'ルールの回答'],
  '依据：{{cites}}': ['Source: {{cites}}', '根拠：{{cites}}'],
  '{{table}} 桌 · 已玩 {{n}} 分钟': ['Table {{table}} · played {{n}} min', '{{table}}卓・{{n}}分プレイ中'],
  '桌费在结账时由前台计算': ['The table fee is calculated at checkout', 'テーブル料金は会計時に計算されます'],
  '暂无预约和拼团': ['No reservations or group games', '予約・募集はありません'],
  '我的预约和拼团': ['My reservations and group games', '予約と募集'],
  '{{time}} · {{count}} 人': [{ one: '{{time}} · {{count}} person', other: '{{time}} · {{count}} people' }, '{{time}}・{{count}}名'],
  '{{time}} 拼团': ['{{time}} group game', '{{time}} 募集'],
  '门店暂未开启积分': ['Points are not enabled at this store', 'この店舗ではポイントを利用していません'],
  '积分 {{n}}': ['{{n}} points', '{{n}}ポイント'],
  '{{days}} 天内有 {{n}} 积分将过期': ['{{n}} points expire within {{days}} days', '{{days}}日以内に{{n}}ポイントが失効します'],
  '空桌 {{free}} / {{total}}': ['Free tables {{free}} / {{total}}', '空席 {{free}} / {{total}}'],
  '{{table}} 桌 · {{count}} 人': [{ one: 'Table {{table}} · {{count}} player', other: 'Table {{table}} · {{count}} players' }, '{{table}}卓・{{count}}名'],
  '{{table}} 桌': ['Table {{table}}', '{{table}}卓'],
  '待领取工单 {{count}} 个': [{ one: '{{count}} open ticket', other: '{{count}} open tickets' }, '未対応のチケット {{count}}件'],
  '等了 {{n}} 分钟': ['Waiting {{n}} min', '{{n}}分待ち'],
  '没有待归位的桌游': ['No games waiting to be shelved', '片付け待ちのゲームはありません'],
  '待归位 {{count}} 盒': [{ one: '{{count}} box to shelve', other: '{{count}} boxes to shelve' }, '片付け待ち {{count}}箱'],
  '今天的助手额度用完了': ["Today's assistant allowance is used up", '本日のアシスタント利用枠を使い切りました'],
  '空桌、价格等基础查询仍可使用；其他问题请找店员。': [
    'Basic lookups such as free tables and prices still work; for anything else, please ask a staff member.',
    '空席や料金などの基本的な検索は引き続き使えます。その他はスタッフにお声がけください。'
  ],
  '问题较复杂，可能需要几十秒': ['This may take up to a minute', '少し時間がかかる場合があります']
}

export default dict
