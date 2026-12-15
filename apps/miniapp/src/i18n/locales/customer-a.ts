import type { Dict } from '@boardgame/i18n'

/** 顾客模式 A 批页面：首页、桌游库、桌游详情、想玩、桌位、游玩中心、支付、点单、组局、我的、拼团、预约 */
const dict: Dict = {
  // C-01 首页
  '到店后由店员开台；开台后用手机碰桌上的 NFC 或扫桌码，确认入桌才开始计时。': [
    'The staff will open a table when you arrive. After that, tap the NFC tag on the table or scan its code, and the timer starts once you confirm check-in.',
    'ご来店後にスタッフが開卓します。その後、テーブルのNFCにタッチするか卓コードをスキャンし、着席登録を確認すると計時が始まります。'
  ],
  '这张桌正在使用。想一起玩可以找店员，或者看看别的空桌。': [
    'This table is in use. Ask the staff if you want to join, or look for another free table.',
    'このテーブルは使用中です。参加したい場合はスタッフにお声がけいただくか、他の空きテーブルをご覧ください。'
  ],
  '这张桌已为预约的客人预留。': ['This table is reserved for a guest with a reservation.', 'このテーブルは予約のお客様用に確保されています。'],
  '这张桌暂停使用。': ['This table is out of service.', 'このテーブルは利用を停止しています。'],
  '今天 {{from}} – {{to}} {{state}}': ['Today {{from}} – {{to}} {{state}}', '本日 {{from}} – {{to}} {{state}}'],
  营业中: ['Open', '営業中'],
  休息中: ['Closed', '休憩中'],
  今天不营业: ['Closed today', '本日休業'],
  立体: ['3D', '立体'],
  平面: ['Flat', '平面'],
  空桌: ['Free tables', '空きテーブル'],
  桌: [{ one: 'table', other: 'tables' }, '卓'],
  桌游在架: ['Games on shelf', '棚のゲーム'],
  盒: [{ one: 'box', other: 'boxes' }, '箱'],
  全店: ['All', '全店'],
  '空 {{n}}': ['{{n}} free', '空き {{n}}'],
  其他桌位: ['Other tables', 'その他のテーブル'],
  '{{count}} 人': [{ one: '{{count}} person', other: '{{count}} people' }, '{{count}}人'],
  '{{count}} 人桌': [{ one: '{{count}}-person table', other: '{{count}}-person table' }, '{{count}}人卓'],
  '切换到店员模式 ›': ['Switch to staff mode ›', 'スタッフモードに切り替え ›'],
  '切换到店长模式 ›': ['Switch to manager mode ›', '店長モードに切り替え ›'],
  '在桌 · {{code}} · {{time}} 开始': ['At table · {{code}} · since {{time}}', '卓上 · {{code}} · {{time}} 開始'],
  游玩中心: ['Play center', 'プレイセンター'],
  '在玩：{{games}}': ['Playing: {{games}}', 'プレイ中：{{games}}'],
  '、': [', ', '、'],
  '；': ['; ', '；'],
  预约这张桌: ['Reserve this table', 'このテーブルを予約'],

  // C-02 桌游库首页
  搜索名称: ['Search by name', '名称で検索'],
  '筛选 ▾': ['Filter ▾', '絞り込み ▾'],
  '{{n}} 人局': [{ one: '{{n}} player', other: '{{n}} players' }, '{{n}}人プレイ'],
  即将到店: ['Coming soon', '入荷予定'],
  '全部 {{n}} 款 ›': ['All {{n}} ›', 'すべて {{n}} 件 ›'],
  最新到店: ['New arrivals', '新着'],
  '{{n}} 款新到': ['{{n}} new', '新着 {{n}} 件'],
  新到: ['New', '新着'],
  全部桌游: ['All games', 'すべてのゲーム'],
  '浏览全部 {{n}} 款桌游': [{ one: 'Browse all {{n}} game', other: 'Browse all {{n}} games' }, 'すべてのゲーム {{n}} 件を見る'],
  '{{n}} 款有在架 · 可按人数、难度、时长、机制筛选 ›': [
    '{{n}} on shelf · filter by players, weight, duration, mechanics ›',
    '{{n}} 件が棚にあります · 人数・難易度・時間・メカニクスで絞り込み ›'
  ],
  '{{n}} 盒可用': ['{{n}} available', '{{n}} 箱利用可'],
  暂无可用: ['Unavailable', '利用不可'],
  '（扩展）': [' (Expansion)', '（拡張）'],
  '{{n}} 分钟': ['{{n}} min', '{{n}}分'],

  // C-03 桌游详情
  链接不完整: ['Incomplete link', 'リンクが不完全です'],
  '这个标签已失效，请联系店员': ['This tag is no longer valid. Please ask the staff.', 'このタグは無効です。スタッフにお問い合わせください。'],
  没有找到这款桌游: ['Game not found', 'このゲームが見つかりません'],
  '已登记到 {{code}}': ['Registered to {{code}}', '{{code}} に登録しました'],
  '已登记到 {{code}}。': ['Registered to {{code}}.', '{{code}} に登録しました。'],
  已撤销评分: ['Rating removed', '評価を取り消しました'],
  '已打分，谢谢': ['Rated. Thank you!', '評価しました。ありがとうございます'],
  '已加入想玩，到店上架时通知你': ['Added to wishlist. We will notify you when it is on the shelf.', '遊びたいリストに追加しました。入荷したらお知らせします'],
  '已加入想玩清单，有货时提醒你': ['Added to wishlist. We will remind you when it is back in stock.', '遊びたいリストに追加しました。在庫が入ったらお知らせします'],
  已加入想玩清单: ['Added to wishlist', '遊びたいリストに追加しました'],
  已移出想玩清单: ['Removed from wishlist', '遊びたいリストから削除しました'],
  '你拿着的这盒 · {{status}}': ['The box you are holding · {{status}}', 'お手元の箱 · {{status}}'],
  去游玩中心: ['Go to Play center', 'プレイセンターへ'],
  '在路上 · 已发货，快到了': ['In transit · shipped, arriving soon', '輸送中 · 出荷済み、まもなく到着'],
  '到店上架后就能借用。': ['You can borrow it once it is on the shelf.', '入荷して棚に並べば借りられます。'],
  '本店已参与众筹，到店上架后才能借用。发货时间以出版方为准。': [
    'The store joined the crowdfunding. You can borrow it once it arrives and is shelved. Shipping dates are set by the publisher.',
    '当店はクラウドファンディングに参加しています。入荷して棚に並んだ後に借りられます。発送時期は出版社に準じます。'
  ],
  '这款现在没有在架的。点“想玩”加入清单，有人归还后提醒你，店里也会考虑补货。': [
    'None on the shelf right now. Tap “Want to play” to add it to your list. We will remind you when one is returned, and the store may restock.',
    '現在棚にありません。「遊びたい」を押すとリストに追加され、返却されたらお知らせします。店舗で補充を検討することもあります。'
  ],
  '已想玩 · 到店会通知你': ['Wanted · we will notify you', '遊びたい済み · 入荷をお知らせします'],
  '想玩，到店通知我': ['Want it, notify me', '遊びたい、入荷通知'],
  已想玩: ['Wanted', '遊びたい済み'],
  想玩: ['Want to play', '遊びたい'],
  '登记中…': ['Registering…', '登録中…'],
  '登记到我的桌 · {{code}}': ['Add to my table · {{code}}', '自分のテーブルに登録 · {{code}}'],
  返回桌游库: ['Back to games', 'ゲーム一覧へ'],
  '{{n}} 星 · {{word}}': [{ one: '{{n}} star · {{word}}', other: '{{n}} stars · {{word}}' }, '{{n}}つ星 · {{word}}'],
  点星星打分: ['Tap a star to rate', '星をタップして評価'],
  玩过才能打分: ['Only players can rate', 'プレイ後に評価できます'],
  我的评分: ['My rating', '自分の評価'],
  '玩过才能打分，可以随时改；只显示平均分，不显示谁打了几分。': [
    'Only players can rate, and you can change it any time. Only the average is shown, not who rated what.',
    'プレイ後に評価でき、いつでも変更できます。平均点のみ表示され、誰が何点を付けたかは表示されません。'
  ],
  评分分布: ['Rating distribution', '評価の分布'],
  '/ 5 · {{n}} 人评分': [{ one: '/ 5 · {{n}} rating', other: '/ 5 · {{n}} ratings' }, '/ 5 · {{n}}人が評価'],
  '{{n}} 星': [{ one: '{{n}} star', other: '{{n}} stars' }, '{{n}}つ星'],

  // C-04 想玩清单
  '没有在架的桌游，有人归还后会提醒你一次。': ['If a game is not on the shelf, we will remind you once when it is returned.', '棚にないゲームは、返却されたときに一度お知らせします。'],
  '还没有想玩的桌游，去桌游库看看': ['No games on your wishlist yet. Browse the games.', '遊びたいゲームはまだありません。ゲーム一覧を見てみましょう。'],
  去桌游库: ['Browse games', 'ゲーム一覧へ'],
  移除: ['Remove', '削除'],

  // C-05 桌位页
  '链接不完整，请重新扫码': ['Incomplete link. Please scan again.', 'リンクが不完全です。もう一度スキャンしてください。'],
  '标签已失效，请联系店员': ['This tag is no longer valid. Please ask the staff.', 'タグが無効です。スタッフにお問い合わせください。'],
  '无效的桌位码，请联系店员': ['Invalid table code. Please ask the staff.', '無効なテーブルコードです。スタッフにお問い合わせください。'],
  就是我: ["That's me", '私です'],
  '确认 {{label}} 是你？绑定后计时从店员登记时算起。': [
    'Confirm that {{label}} is you? After linking, the timer counts from when the staff checked you in.',
    '{{label}} はあなたですか？紐付け後、計時はスタッフが登録した時点から数えます。'
  ],
  已绑定: ['Linked', '紐付けました'],
  暂停使用: ['Out of service', '利用停止中'],
  已开台: ['Open', '開卓済み'],
  '这张桌暂时停用，请联系店员安排其他桌位。': ['This table is out of service. Please ask the staff for another table.', 'このテーブルは一時停止中です。スタッフに別のテーブルをご案内いただいてください。'],
  '还没开台，请联系店员登记入桌。': ['The table is not open yet. Please ask the staff to check you in.', 'まだ開卓されていません。スタッフに着席登録をお願いしてください。'],
  '你正在 {{code}} 计时，如需换桌请联系店员。': ['Your timer is running at {{code}}. To move tables, please ask the staff.', '{{code}} で計時中です。テーブル移動はスタッフにお問い合わせください。'],
  '登录后可以按访客编号绑定自己的计时（可选，不绑定也能正常游玩）。': [
    'After signing in, you can link your timer by guest no. (optional; you can play without linking).',
    'ログイン後、ゲスト番号で自分の計時を紐付けできます（任意。紐付けなしでも遊べます）。'
  ],
  登录并绑定我的计时: ['Sign in and link my timer', 'ログインして計時を紐付け'],
  选择你的访客编号: ['Choose your guest no.', 'ゲスト番号を選択'],
  '编号请问店员；绑定后可以在“游玩中心”查看自己的计时。': [
    'Ask the staff for your number. Once linked, you can see your timer in “Play center”.',
    '番号はスタッフにお尋ねください。紐付け後は「プレイセンター」で自分の計時を確認できます。'
  ],
  '{{label}} · {{time}} 开始': ['{{label}} · since {{time}}', '{{label}} · {{time}} 開始'],
  '本桌没有待绑定的访客，请联系店员。': ['No guests to link at this table. Please ask the staff.', 'このテーブルに紐付け待ちのゲストはいません。スタッフにお問い合わせください。'],
  返回首页: ['Back to home', 'ホームへ'],

  // C-06 游玩中心
  '已在处理，请稍候': ['Already being handled. Please wait.', '対応中です。しばらくお待ちください'],
  已通知店员: ['Staff notified', 'スタッフに通知しました'],
  撤回呼叫: ['Withdraw call', '呼び出しを取り消す'],
  '撤回“{{name}}”？': ['Withdraw “{{name}}”?', '「{{name}}」を取り消しますか？'],
  '你当前没有在计时。到店后请店员登记，再扫桌上的二维码绑定。': [
    'Your timer is not running. After arriving, ask the staff to check you in, then scan the QR code on the table to link.',
    '現在計時していません。ご来店後にスタッフへ着席登録を依頼し、テーブルのQRコードをスキャンして紐付けてください。'
  ],
  '我的计时 · {{time}} 开始': ['My timer · since {{time}}', '自分の計時 · {{time}} 開始'],
  计时中: ['Running', '計時中'],
  '从店员登记入桌时开始计时；费用在前台结账时由店员报价': [
    'The timer starts when the staff check you in. The fee is quoted by the staff at checkout.',
    'スタッフが着席登録した時点から計時を開始します。料金は会計時にスタッフが見積もります。'
  ],
  本桌桌游: ['Games at this table', 'このテーブルのゲーム'],
  '{{n}} 盒': [{ one: '{{n}} box', other: '{{n}} boxes' }, '{{n}}箱'],
  '记一局 ›': ['Log a match ›', '対戦を記録 ›'],
  '还没有登记。扫一下盒子上的码就能登记到本桌': ['None added yet. Scan the code on a box to add it to this table.', 'まだ登録がありません。箱のコードをスキャンするとこのテーブルに登録できます'],
  '{{time}} 登记': ['added {{time}}', '{{time}} 登録'],
  扫盒子登记: ['Scan a box to add', '箱をスキャンして登録'],
  '玩完放在桌上即可，店员会归位': ['When you finish, just leave it on the table. The staff will reshelve it.', 'プレイ後はテーブルに置いたままで構いません。スタッフが棚に戻します'],
  我的点单: ['My orders', '自分の注文'],
  还没有点单: ['No orders yet', '注文はまだありません'],
  挂到结账: ['Added to checkout', '会計に追加'],
  '结账时一起付；要取消请找店员': ['Paid together at checkout. To cancel, ask the staff.', '会計時にまとめて支払います。取り消しはスタッフにお声がけください'],
  '结账请到前台，出示会员码即可': ['Please check out at the front desk and show your member code.', '会計はフロントで会員コードをどうぞ'],

  // C-07 订单支付 / C-08 / C-09
  补缴欠款: ['Pay outstanding balance', '未払い分の支払い'],
  购买会员卡: ['Buy membership card', '会員カード購入'],
  已取消支付: ['Payment cancelled', '支払いをキャンセルしました'],
  已使用优惠券: ['Coupon applied', 'クーポンを使用しました'],
  已不用优惠券: ['Coupon removed', 'クーポンの使用を解除しました'],
  '从储值余额扣 {{amount}}': ['Deduct {{amount}} from stored value', 'チャージ残高から {{amount}} を差し引きます'],
  '余额 {{amount}} 不够，先全部扣除，剩余部分再用其他方式支付': [
    'Balance {{amount}} is not enough. It will be used up first, and the rest paid another way.',
    '残高 {{amount}} では足りません。先に全額を差し引き、残りは他の方法でお支払いください'
  ],
  储值支付: ['Pay with stored value', 'チャージ残高で支払い'],
  支付成功: ['Payment succeeded', '支払い完了'],
  已用储值支付一部分: ['Part paid with stored value', 'チャージ残高で一部を支払いました'],
  '报价有效 {{remain}}': ['Quote valid {{remain}}', '見積有効 {{remain}}'],
  '报价已过期，请让店员重新报价后再扫码': ['The quote has expired. Ask the staff to re-quote, then scan again.', '見積の有効期限が切れました。スタッフに再見積を依頼してからスキャンしてください'],
  订单支付: ['Order payment', '注文の支払い'],
  '订单 {{code}}': ['Order {{code}}', '注文 {{code}}'],
  '换券 ›': ['Change ›', '変更 ›'],
  '选券 ›': ['Choose ›', '選択 ›'],
  未使用: ['Not used', '未使用'],
  '可减 {{amount}}': ['Save {{amount}}', '{{amount}} 割引'],
  这张订单用不了: ['Not valid for this order', 'この注文には使えません'],
  不用优惠券: ['No coupon', 'クーポンを使わない'],
  应付: ['Due', 'お支払い額'],
  已付: ['Paid', '支払い済み'],
  订单合计: ['Order total', '注文合計'],
  用储值支付: ['Pay with stored value', 'チャージ残高で支払い'],
  '部分商品不能用储值支付，储值最多付原价 {{amount}}，其余请用微信支付': [
    'Some items cannot be paid with stored value. Stored value covers at most {{amount}} at list price; pay the rest with WeChat Pay.',
    '一部の商品はチャージ残高で支払えません。チャージ残高は定価で最大 {{amount}} までで、残りはWeChat Payでお支払いください'
  ],
  '金额以门店系统的报价为准；报价过期请让店员重新报价。付款后以系统确认为准，确认前显示“处理中”。': [
    'The amount follows the quote in the store system. If it expires, ask the staff to re-quote. Payment is final once the system confirms it; until then it shows “Processing”.',
    '金額は店舗システムの見積に従います。期限切れの場合はスタッフに再見積を依頼してください。支払いはシステムの確認をもって確定し、確認前は「処理中」と表示されます。'
  ],
  '已付清，谢谢光临': ['Paid in full. Thank you!', 'お支払い完了。ご来店ありがとうございました'],
  '处理中…': ['Processing…', '処理中…'],
  '正在确认…': ['Confirming…', '確認中…'],
  '正在等待支付平台确认，请稍候…': ['Waiting for the payment platform to confirm. Please wait…', '決済プラットフォームの確認を待っています。しばらくお待ちください…'],
  '已付清，欢迎下次再来': ['Paid in full. See you next time!', 'お支払い完了。またのお越しをお待ちしています'],
  '本次支付 {{amount}}': ['Paid {{amount}}', '今回の支払い {{amount}}'],
  '支付成功 {{amount}}': ['Payment succeeded {{amount}}', '支払い完了 {{amount}}'],
  订单还有未付金额: ['The order still has an unpaid amount', '注文にまだ未払い額があります'],
  '这笔支付没有完成。如已扣款，请联系店员核对。': ['This payment was not completed. If you were charged, please contact the staff.', 'この支払いは完了していません。引き落とし済みの場合はスタッフにご連絡ください。'],
  返回订单: ['Back to order', '注文に戻る'],
  回到首页: ['Home', 'ホームへ'],
  '已下单，结账时一起付': ['Ordered. Pay at checkout.', '注文しました。会計時にまとめて支払います'],

  // C-10 组局
  '确定取消这条预约？': ['Cancel this reservation?', 'この予約をキャンセルしますか？'],
  '距开始不足 {{hours}} 小时，押金不退。确定取消？': [
    'Less than {{hours}} h before the start; the deposit is non-refundable. Cancel anyway?',
    '開始まで {{hours}} 時間を切っているため、デポジットは返金されません。キャンセルしますか？'
  ],
  '押金将原路退回。确定取消？': ['The deposit will be refunded to the original payment method. Cancel?', 'デポジットは元の支払い方法に返金されます。キャンセルしますか？'],
  取消预约: ['Cancel reservation', '予約キャンセル'],
  '押金 {{amount}} 未退': ['Deposit {{amount}} not refunded', 'デポジット {{amount}} 返金なし'],
  '押金已退 {{amount}}': ['Deposit refunded {{amount}}', 'デポジット返金済み {{amount}}'],
  '押金 {{amount}} 已付': ['Deposit {{amount}} paid', 'デポジット {{amount}} 支払い済み'],
  '押金 {{amount}}': ['Deposit {{amount}}', 'デポジット {{amount}}'],
  组局: ['Groups', '募集'],
  全部日期: ['All dates', 'すべての日付'],
  新手友好: ['Beginner-friendly', '初心者歓迎'],
  只看有空位: ['Open spots only', '空きありのみ'],
  我的拼团: ['My group play', '自分の募集卓'],
  '暂时没有拼团，发起一个吧': ['No group play yet. Start one!', '募集卓はまだありません。作ってみましょう'],
  发起拼团: ['Start group play', '募集卓を作る'],
  新建预约: ['New reservation', '新規予約'],
  '选好时间和人数，店员到时为你安排桌位': ['Pick a time and party size, and the staff will arrange a table for you.', '日時と人数を選ぶと、スタッフがテーブルをご用意します'],
  我的预约: ['My reservations', '自分の予約'],
  还没有预约: ['No reservations yet', '予約はまだありません'],
  '已为你预留 {{code}}': ['{{code}} is held for you', '{{code}} を確保しました'],
  '想玩：{{names}}': ['Want to play: {{names}}', '遊びたい：{{names}}'],
  '原因：{{reason}}': ['Reason: {{reason}}', '理由：{{reason}}'],
  付押金: ['Pay deposit', 'デポジット支払い'],
  '到店后告诉店员你的预约，店员会为你安排桌位。': ['After arriving, tell the staff about your reservation and they will arrange a table.', 'ご来店後、予約をスタッフにお伝えください。テーブルをご案内します。'],

  // C-11 我的
  注销账号: ['Delete account', 'アカウント削除'],
  '注销后资料会被清除、无法恢复，账务记录按规定匿名保留。确定注销吗？': [
    'Your data will be erased and cannot be restored. Financial records are kept anonymously as required. Delete your account?',
    '削除するとデータは消去され、復元できません。会計記録は規定に従い匿名化して保管されます。削除しますか？'
  ],
  账号已注销: ['Account deleted', 'アカウントを削除しました'],
  暂时不能注销: ['Cannot delete right now', '現在は削除できません'],
  会员中心: ['Membership', '会員センター'],
  积分与徽章: ['Points & badges', 'ポイントとバッジ'],
  '{{points}} 分 · {{badges}} 枚徽章': ['{{points}} pts · {{badges}} badges', '{{points}} pt · バッジ {{badges}} 個'],
  我的账单: ['My bills', '自分の請求'],
  我的租借: ['My rentals', '自分のレンタル'],
  我的对局: ['My matches', '自分の対戦'],
  设置与隐私: ['Settings & privacy', '設定とプライバシー'],
  '{{name}} · {{date}} 到期': ['{{name}} · expires {{date}}', '{{name}} · {{date}} 期限'],
  普通用户: ['Regular user', '一般ユーザー'],
  储值余额: ['Stored value', 'チャージ残高'],
  '{{n}} 张': [{ one: '{{n}} coupon', other: '{{n}} coupons' }, '{{n}}枚'],
  '{{n}} 次': [{ one: '{{n}} visit', other: '{{n}} visits' }, '{{n}}回'],
  本月到店: ['Visits this month', '今月の来店'],
  储值流水: ['Stored value history', 'チャージ履歴'],
  '含赠送 {{amount}}': ['incl. bonus {{amount}}', '特典分 {{amount}} 含む'],
  收起: ['Collapse', '閉じる'],
  暂无流水: ['No transactions', '履歴はありません'],
  出示会员码: ['Show member code', '会員コードを表示'],
  '入桌绑定、结账扣储值时给店员扫': ['Let the staff scan it for check-in linking or stored-value checkout', '着席登録の紐付けや会計時のチャージ残高利用でスタッフにスキャンしてもらいます'],
  '未补缴的欠款 {{amount}}': ['Outstanding balance {{amount}}', '未払いの金額 {{amount}}'],
  '补缴前不能入桌、预约或参加组局。': ['You cannot check in, reserve or join group play until it is paid.', 'お支払いいただくまで、着席登録・予約・募集卓への参加はできません。'],
  '{{amount}} 去补缴 ›': ['{{amount}} Pay now ›', '{{amount}} 支払いへ ›'],
  个人数据: ['My stats', '個人データ'],
  '游玩时长、玩过的桌游、月度报告': ['Play time, games played, monthly report', 'プレイ時間、遊んだゲーム、月次レポート'],
  看看: ['View', '見る'],
  扫一扫: ['Scan', 'スキャン'],
  切换到店员模式: ['Switch to staff mode', 'スタッフモードに切り替え'],
  切换到店长模式: ['Switch to manager mode', '店長モードに切り替え'],
  允许出现在别人的同伴列表中: ["Appear in others' companion lists", '他の人の同伴者リストに表示する'],
  退出登录: ['Sign out', 'ログアウト'],

  // 拼团详情 / 发起 / 预约
  '{{name}} · {{slot}} · 还差 {{count}} 人成团': [
    '{{name}} · {{slot}} · {{count}} more needed',
    '{{name}} · {{slot}} · あと {{count}} 人で成立'
  ],
  开放式拼团: ['Open group play', 'オープン募集卓'],
  一起来拼团: ['Join a group play', '一緒に遊びましょう'],
  已加入: ['Joined', '参加しました'],
  退出拼团: ['Leave group', '募集卓から退出'],
  '确定退出这个拼团？': ['Leave this group?', 'この募集卓から退出しますか？'],
  已退出: ['Left', '退出しました'],
  取消拼团: ['Cancel group', '募集卓をキャンセル'],
  '取消后所有成员都会收到通知。确定取消？': ['All members will be notified. Cancel?', 'キャンセルすると全メンバーに通知されます。キャンセルしますか？'],
  '成员（{{n}}）': ['Members ({{n}})', 'メンバー（{{n}}）'],
  '（发起人）': [' (organizer)', '（主催者）'],
  '（我）': [' (me)', '（自分）'],
  '截止加入：{{time}}': ['Join by: {{time}}', '参加締切：{{time}}'],
  已截止加入: ['Joining closed', '参加受付終了'],
  加入拼团: ['Join group', '募集卓に参加'],
  分享: ['Share', '共有'],
  '链接已复制，发给朋友吧': ['Link copied. Send it to your friends!', 'リンクをコピーしました。友達に送りましょう'],
  '已成团！到店后告诉店员你的拼团，店员会为你们安排桌位。': [
    'Group formed! After arriving, tell the staff about your group and they will arrange a table.',
    '成立しました！ご来店後、募集卓についてスタッフにお伝えください。テーブルをご案内します。'
  ],
  已发起: ['Group started', '作成しました'],
  已修改: ['Updated', '変更しました'],
  已预约: ['Reserved', '予約しました'],
  保存修改: ['Save changes', '変更を保存'],
  提交预约: ['Submit reservation', '予約を送信']
}
export default dict
