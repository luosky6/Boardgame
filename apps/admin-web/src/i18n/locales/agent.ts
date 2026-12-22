import type { Dict } from '@boardgame/i18n'

/** M-06 门店助手设置和运行记录（S27a） */
const dict: Dict = {
  '门店助手': ['Store assistant', '店舗アシスタント'],
  '运行记录': ['Run log', '実行記録'],
  '每天模型费用': ['Model cost today', '本日のモデル費用'],
  '上限在「门店助手」页设置，规则问答和门店助手合计': [
    'The limit is set on the Store assistant tab and covers both rules answers and the store assistant',
    '上限は「店舗アシスタント」タブで設定します（ルール回答と店舗アシスタントの合計）'
  ],
  '每位顾客每天': ['Per customer per day', '顧客1人あたり1日'],
  '用完后当天只能用基础查询': ['Once used up, only basic lookups work for the rest of the day', '使い切るとその日は基本検索のみ利用できます'],
  '每位店员每天': ['Per staff member per day', 'スタッフ1人あたり1日'],
  '全店每天': ['Whole store per day', '店舗全体で1日'],
  '含规则问答，不含店长': ['Includes rules answers; excludes the manager', 'ルール回答を含み、店長は含みません'],
  '顾客每个问题': ['Per customer question', '顧客の質問1件あたり'],
  '店员每个问题': ['Per staff question', 'スタッフの質問1件あたり'],
  '店长每个问题': ['Per manager question', '店長の質問1件あたり'],
  '店长没有每天上限，只有这一项': ['The manager has no daily limit, only this one', '店長には1日の上限がなく、この項目のみです'],
  '推荐桌游': ['Game suggestions', 'ゲームのおすすめ'],
  '桌游详情': ['Game details', 'ゲーム詳細'],
  '我的计时和消费': ['My play time and orders', '自分のプレイ時間と注文'],
  '我的预约和拼团': ['My reservations and group games', '予約と募集'],
  '我的积分': ['My points', '自分のポイント'],
  '桌况（店员）': ['Table board (staff)', '卓の状況（スタッフ）'],
  '桌游位置（店员）': ['Game locations (staff)', 'ゲームの場所（スタッフ）'],
  '待领取工单（店员）': ['Open tickets (staff)', '未対応チケット（スタッフ）'],
  '待归位（店员）': ['To shelve (staff)', '片付け待ち（スタッフ）'],
  '未入桌顾客': ['Customer not seated', '未着席の顧客'],
  '在桌顾客': ['Seated customer', '着席中の顧客'],
  '额度用完': ['Limit reached', '利用枠超過'],
  '步数上限': ['Step limit', 'ステップ上限'],
  '时间上限': ['Time limit', '時間上限'],
  '费用上限': ['Cost limit', '費用上限'],
  '模型出错': ['Model error', 'モデルエラー'],
  '中断': ['Interrupted', '中断'],
  '门店助手用规则问答的开关和名字；规则问答关闭时，只剩基础查询。': [
    'The store assistant uses the rules tab’s switch and name; when rules answers are off, only basic lookups remain.',
    '店舗アシスタントはルール回答のオン／オフと名前を使います。ルール回答がオフのときは基本検索のみになります。'
  ],
  '未入桌顾客可以自由提问': ['Customers who are not seated can ask freely', '未着席の顧客も自由に質問できる'],
  '只对已登录的顾客；没登录的访客始终只能用基础查询': ['Applies to signed-in customers only; visitors who are not signed in can only use basic lookups', 'ログイン済みの顧客のみ。未ログインの訪問者は常に基本検索のみ'],
  '调用一次模型算一步': ['Each model call counts as one step', 'モデルの呼び出し1回を1ステップとします'],
  '步': [{ one: 'step', other: 'steps' }, 'ステップ'],
  '每个问题最长': ['Longest per question', '質問1件あたり最長'],
  '带上最近几轮对话': ['Recent turns to include', '直近の会話を含める数'],
  '只带问题和文字回答': ['Only questions and text answers are included', '質問と文章の回答のみ含めます'],
  '轮': [{ one: 'turn', other: 'turns' }, '回'],
  '可以使用的工具': ['Tools the assistant may use', '使えるツール'],
  '关闭后助手看不到这个工具，也不能调用': ['When off, the assistant neither sees nor can call this tool', 'オフにすると、アシスタントはこのツールを見ることも呼び出すこともできません'],
  '规则问答的费用也计入这里的上限；用完后提示找店员，基础查询不受影响。': [
    'Rules answers also count toward these limits. When used up, users are asked to see a staff member; basic lookups are not affected.',
    'ルール回答の費用もここの上限に含まれます。使い切るとスタッフへの案内を表示し、基本検索には影響しません。'
  ],
  '保存门店助手设置': ['Save store assistant settings', '店舗アシスタントの設定を保存'],
  '当天模型费用 {{amount}} 元': ['Model cost for the day: ¥{{amount}}', '当日のモデル費用 {{amount}}元'],
  '提问的人': ['Asked by', '質問者'],
  '处理方式': ['Handled as', '処理方法'],
  '用到的工具': ['Tools used', '使用したツール'],
  '步数': ['Steps', 'ステップ数'],
  '被拒绝': ['Refused', '拒否'],
  '结束原因': ['Ended by', '終了理由'],
  '费用（元）': ['Cost (¥)', '費用（元）'],
  '用时（秒）': ['Time (s)', '所要時間（秒）']
}

export default dict
