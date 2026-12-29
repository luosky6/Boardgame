/* 由 make api 从 backend/app/plt/dict_defaults.py 生成，不要手改。i18n-exempt-file */

/** 类型 → [键值, 中文, 英文, 日文, 颜色]；顺序就是显示顺序 */
export const DEFAULTS = {
  'str.floor_status': [
    ['FREE', '空闲', 'Available', '空き', 'green'],
    ['BUSY', '使用中', 'In use', '使用中', 'brand'],
    ['HELD', '已预留', 'Reserved', '予約済み', 'orange'],
    ['OFF', '停用', 'Disabled', '停止中', 'gray']
  ],
  'str.layout_kind': [
    ['TABLE', '桌位', 'Table', 'テーブル', null],
    ['SHELF', '货架', 'Shelf', '棚', null],
    ['WALL', '墙', 'Wall', '壁', null],
    ['DOOR', '门', 'Door', 'ドア', null],
    ['LABEL', '文字', 'Text', 'テキスト', null],
    ['ROOM', '区域', 'Area', 'エリア', null],
    ['STAIRS', '楼梯', 'Stairs', '階段', null],
    ['PLANT', '绿植', 'Plant', '観葉植物', null],
    ['DESK', '前台', 'Counter', 'カウンター', null],
    ['WINDOW', '窗', 'Window', '窓', null]
  ],
  'txn.order_status': [
    ['QUOTED', '待支付', 'Awaiting payment', '支払い待ち', 'orange'],
    ['OUTSTANDING', '欠款', 'Outstanding', '未払い', 'red'],
    ['PAID', '已付清', 'Paid', '支払い済み', 'green'],
    ['VOIDED', '已作废', 'Voided', '無効', 'gray'],
    ['WRITTEN_OFF', '坏账', 'Written off', '貸倒れ', 'gray']
  ],
  'txn.coupon_status': [
    ['AVAILABLE', '可用', 'Available', '利用可', 'green'],
    ['LOCKED', '结账中', 'In checkout', '会計中', 'orange'],
    ['USED', '已使用', 'Used', '使用済み', 'gray'],
    ['REVOKED', '已作废', 'Voided', '無効', 'red']
  ],
  'txn.refund_status': [
    ['PENDING', '处理中', 'Processing', '処理中', 'orange'],
    ['SUCCEEDED', '成功', 'Succeeded', '成功', 'green'],
    ['FAILED', '失败', 'Failed', '失敗', 'red']
  ],
  'txn.pricing_status': [
    ['DRAFT', '草稿', 'Draft', '下書き', 'orange'],
    ['PUBLISHED', '已发布', 'Published', '公開済み', 'green'],
    ['RETIRED', '已停用', 'Disabled', '無効', 'gray']
  ],
  'txn.recon_status': [
    ['BALANCED', '已平', 'Balanced', '一致', 'green'],
    ['HAS_DIFF', '有差异', 'Has diff', '差異あり', 'orange'],
    ['RESOLVED', '已处理', 'Resolved', '対応済み', 'gray']
  ],
  'txn.order_source': [
    ['CHECKOUT', '结账', 'Checkout', '会計', null],
    ['SEAT_DEBT', '代结账欠款', 'Unpaid on-behalf checkout', '代理会計の未払い', null],
    ['WRITE_OFF', '登记坏账', 'Write-off', '貸倒れ登録', null],
    ['MEMBERSHIP', '会员卡', 'Membership card', '会員カード', null],
    ['TOPUP', '储值充值', 'Stored-value top-up', 'チャージ', null],
    ['PRODUCT', '点单', 'Order', '注文', null],
    ['RSV_DEPOSIT', '预约押金', 'Reservation deposit', '予約デポジット', null],
    ['RENTAL_DEPOSIT', '租借押金', 'Rental deposit', 'レンタルデポジット', null],
    ['RENTAL_FEE', '租借费用', 'Rental fee', 'レンタル料金', null]
  ],
  'txn.pay_channel': [
    ['WECHAT', '微信支付', 'WeChat Pay', 'WeChat Pay', null],
    ['CASH', '现金', 'Cash', '現金', null],
    ['OTHER_OFFLINE', '店内收款码 / 其他', 'In-store QR / other', '店内QR決済 / その他', null],
    ['WALLET', '储值', 'Stored value', 'チャージ残高', null],
    ['VOUCHER', '团购券', 'Group-buy voucher', '共同購入券', null]
  ],
  'txn.coupon_kind': [
    ['AMOUNT_OFF', '满减', 'Spend & save', '割引', null],
    ['PERCENT_OFF', '折扣', 'Discount', '割合割引', null],
    ['HOURS', '抵扣时长', 'Time credit', '時間割引', null]
  ],
  'txn.promotion_kind': [
    ['TIME_DISCOUNT', '限时折扣', 'Timed discount', '期間限定割引', null],
    ['PACKAGE', '时长套餐', 'Time package', '時間パック', null],
    ['NEW_CUSTOMER', '新客首单', 'New-customer first order', '新規顧客の初回', null]
  ],
  'txn.voucher_kind': [
    ['FIXED_AMOUNT', '抵扣金额', 'Fixed amount', '金額で割引', null],
    ['HOURS', '抵扣时长', 'Time credit', '時間割引', null]
  ],
  'txn.pay_timing': [
    ['AT_CHECKOUT', '挂到结账', 'Add to checkout', '会計にまとめる', null],
    ['IMMEDIATE', '下单即付', 'Pay on order', '注文時に支払い', null]
  ],
  'txn.day_type': [
    ['WORKDAY', '工作日', 'Weekday', '平日', null],
    ['HOLIDAY', '周末节假日', 'Weekend/holiday', '週末・祝日', null]
  ],
  'txn.recon_result': [
    ['MATCHED', '一致', 'Matched', '一致', null],
    ['AMOUNT_MISMATCH', '金额不一致', 'Amount mismatch', '金額不一致', null],
    ['ONLY_EXTERNAL', '只在对方', 'Only on their side', '相手側のみ', null],
    ['ONLY_INTERNAL', '只在系统', 'Only in system', 'システムのみ', null]
  ],
  'txn.recon_item_kind': [
    ['PAY', '支付', 'Payment', '支払い', null],
    ['REFUND', '退款', 'Refund', '返金', null],
    ['VOUCHER', '券', 'Voucher', 'クーポン', null],
    ['TOTAL', '合计', 'Total', '合計', null]
  ],
  'txn.voucher_platform': [
    ['MEITUAN', '美团', 'Meituan', '美団', null],
    ['DOUYIN', '抖音', 'Douyin', 'Douyin', null],
    ['DIANPING', '大众点评', 'Dianping', '大衆点評', null]
  ],
  'mbr.membership_state': [
    ['VALID', '有效', 'Valid', '有効', 'green'],
    ['NOT_STARTED', '未开始', 'Not started', '開始前', 'orange'],
    ['EXPIRED', '已到期', 'Expired', '期限切れ', 'gray'],
    ['SUSPENDED', '已停用', 'Disabled', '無効', 'red'],
    ['REFUNDED', '已退款', 'Refunded', '返金済み', 'gray']
  ],
  'mbr.redemption_status': [
    ['PENDING', '待领取', 'Unclaimed', '未受付', 'brand'],
    ['USED', '已领取', 'Collected', '受け取り済み', 'green'],
    ['ISSUED', '已发券', 'Coupon sent', 'クーポン送付済み', 'green'],
    ['CANCELLED', '已取消', 'Cancelled', 'キャンセル済み', 'gray'],
    ['EXPIRED', '已过期', 'Expired', '期限切れ', 'gray']
  ],
  'mbr.wallet_type': [
    ['TOPUP', '充值', 'Top-up', 'チャージ', null],
    ['BONUS', '充值赠送', 'Top-up bonus', 'チャージ特典', null],
    ['SPEND', '消费', 'Spend', '利用', null],
    ['REFUND', '退款', 'Refund', '返金', null],
    ['REVERSAL', '调整', 'Adjustment', '調整', null]
  ],
  'mbr.points_kind': [
    ['EARN_SPEND', '消费', 'Spend', '利用', null],
    ['EARN_VISIT', '到店', 'Visit', '来店', null],
    ['EARN_RATING', '评分', 'Rating', '評価', null],
    ['EARN_REFERRAL', '邀请好友', 'Invite friends', '友達紹介', null],
    ['REDEEM', '兑换', 'Redeem', '交換', null],
    ['REDEEM_RETURN', '兑换退回', 'Redeem returned', '交換取消', null],
    ['REVERSE', '退款扣回', 'Refund clawback', '返金による減算', null],
    ['EXPIRE', '过期', 'Expired', '期限切れ', null],
    ['ADJUST', '门店调整', 'Store adjustment', '店舗による調整', null]
  ],
  'mbr.stage': [
    ['NEVER', '未到店', 'Never visited', '未来店', null],
    ['NEW', '新客', 'New', '新規', null],
    ['ACTIVE', '活跃', 'Active', 'アクティブ', null],
    ['DORMANT', '沉睡', 'Dormant', '休眠', null],
    ['LOST', '流失', 'Lost', '離脱', null]
  ],
  'mbr.segment': [
    ['VALUE', '重要价值', 'High value', '重要顧客', null],
    ['RETAIN', '重要挽留', 'Retain', '重要・要引き留め', null],
    ['POTENTIAL', '潜力', 'Potential', '見込み', null],
    ['GENERAL', '一般', 'General', '一般', null],
    ['NONE', '未到店', 'Never visited', '未来店', null]
  ],
  'mbr.member_filter': [
    ['ALL', '全部', 'All', 'すべて', null],
    ['MEMBER', '只会员', 'Members only', '会員のみ', null],
    ['NON_MEMBER', '只非会员', 'Non-members only', '非会員のみ', null]
  ],
  'mbr.badge_kind': [
    ['TITLES_PLAYED', '玩过的作品数', 'Titles played', 'プレイしたタイトル数', null],
    ['VISITS', '到店天数', 'Visit days', '来店日数', null],
    ['MECHANIC', '玩过某机制的作品数', 'Titles played with a mechanic', '特定メカニクスのタイトル数', null],
    ['RATINGS', '评分次数', 'Ratings given', '評価回数', null]
  ],
  'rsv.reservation_status': [
    ['PENDING', '待付押金', 'Awaiting deposit', 'デポジット待ち', 'orange'],
    ['CONFIRMED', '已确认', 'Confirmed', '確定', 'green'],
    ['ARRIVED', '已到店', 'Arrived', '来店済み', 'green'],
    ['CANCELLED', '已取消', 'Cancelled', 'キャンセル済み', 'gray'],
    ['NO_SHOW', '爽约', 'No-show', '無断キャンセル', 'red']
  ],
  'rsv.party_status': [
    ['OPEN', '招募中', 'Recruiting', '募集中', 'brand'],
    ['CONFIRMED', '已成团', 'Group formed', '成立', 'green'],
    ['COMPLETED', '已结束', 'Ended', '終了', 'gray'],
    ['CANCELLED', '已取消', 'Cancelled', 'キャンセル済み', 'gray']
  ],
  'rsv.experience': [
    ['ANY', '经验不限', 'Any experience', '経験不問', null],
    ['PLAYED', '需玩过', 'Must have played', 'プレイ経験者', null],
    ['EXPERT', '需熟练', 'Experienced only', '熟練者のみ', null]
  ],
  'ops.ticket_status': [
    ['OPEN', '待处理', 'Pending', '未対応', 'brand'],
    ['IN_PROGRESS', '处理中', 'Processing', '処理中', 'orange'],
    ['DONE', '已完成', 'Done', '完了', 'green'],
    ['CANCELLED', '已取消', 'Cancelled', 'キャンセル済み', 'gray']
  ],
  'ops.ticket_type': [
    ['CALL', '呼叫店员', 'Call staff', 'スタッフ呼び出し', null],
    ['CHECKOUT_HELP', '结账协助', 'Checkout help', '会計サポート', null],
    ['ORDER', '点单', 'Order', '注文', null],
    ['TEACH', '教学', 'Teaching', 'インスト', null],
    ['RULES', '规则讲解', 'Rules explanation', 'ルール解説', null],
    ['CLEAN', '清理', 'Cleanup', '片付け', null],
    ['RESHELVE', '归位', 'Reshelve', '棚戻し', null],
    ['REPAIR', '维修', 'Repair', '修理', null],
    ['OTHER', '其他', 'Other', 'その他', null]
  ],
  'ops.exception_type': [
    ['DEBT', '欠款', 'Outstanding', '未払い', null],
    ['BAD_DEBT', '坏账', 'Written off', '貸倒れ', null],
    ['OVERTIME_SEAT', '超时未结账', 'Overtime, not checked out', '時間超過・未会計', null],
    ['PAYMENT_MISMATCH', '支付金额不符', 'Payment amount mismatch', '支払金額の不一致', null],
    ['PAID_ON_VOID', '作废后到账', 'Paid after void', '無効後の入金', null],
    ['RENTAL_OVERDUE', '租借逾期', 'Rental overdue', 'レンタル延滞', null],
    ['DEVICE_OFFLINE', '设备离线', 'Device offline', 'デバイスオフライン', null],
    ['REFUND_FAILED', '退款失败', 'Refund failed', '返金失敗', null]
  ],
  'ops.checklist_kind': [
    ['OPEN', '开店', 'Opening', '開店', null],
    ['DAILY', '日常', 'Daily', '日常', null],
    ['CLOSE', '闭店', 'Closing', '閉店', null]
  ],
  'ops.unmet_kind': [
    ['TABLE_FULL', '满桌被拒', 'Turned away (full)', '満席でお断り', null],
    ['GAME_UNAVAILABLE', '想玩的桌游没有', 'Wanted game unavailable', '遊びたいゲームがない', null],
    ['OTHER', '其他', 'Other', 'その他', null]
  ],
  'gam.copy_status': [
    ['ON_SHELF', '在架', 'On shelf', '棚にあり', 'green'],
    ['ON_TABLE', '在桌', 'On table', '卓上', 'brand'],
    ['TO_RESHELVE', '待归位', 'To reshelve', '返却待ち', 'orange'],
    ['INSPECTION', '检查中', 'Under inspection', '点検中', 'orange'],
    ['MAINTENANCE', '维修中', 'In repair', '修理中', 'red'],
    ['RENTED', '已租出', 'Rented out', 'レンタル中', 'violet'],
    ['RETIRED', '已退役', 'Retired', '退役済み', 'gray']
  ],
  'gam.rental_status': [
    ['PENDING', '待付押金', 'Awaiting deposit', 'デポジット待ち', 'orange'],
    ['ACTIVE', '租借中', 'Rented out', 'レンタル中', 'brand'],
    ['OVERDUE', '已逾期', 'Overdue', '延滞中', 'red'],
    ['RETURNED', '已归还', 'Returned', '返却済み', 'green'],
    ['CANCELLED', '已取消', 'Cancelled', 'キャンセル済み', 'gray'],
    ['LOST', '已丢失', 'Lost', '紛失', 'red']
  ],
  'gam.arrival_status': [
    ['ARRIVED', '已到店', 'Arrived', '入荷済み', null],
    ['CROWDFUNDING', '众筹中', 'Crowdfunding', 'クラファン中', null],
    ['IN_TRANSIT', '在路上', 'In transit', '輸送中', null]
  ],
  'gam.condition': [
    ['OK', '完好', 'Intact', '良好', null],
    ['MISSING', '缺件', 'Missing parts', '欠品', null],
    ['DAMAGED', '损坏', 'Damaged', '破損', null]
  ],
  'gam.inspect_reason': [
    ['USAGE', '使用次数到了', 'Usage count reached', '使用回数に到達', null],
    ['AGE', '间隔天数到了', 'Interval reached', '間隔日数に到達', null],
    ['MANUAL', '手动发起', 'Manual', '手動', null]
  ],
  'gam.relation_kind': [
    ['REQUIRES', '需要', 'Requires', '必要', null],
    ['COMPATIBLE_WITH', '兼容', 'Compatible with', '互換', null],
    ['LANGUAGE_VARIANT_OF', '另一语言版本', 'Language variant of', '別言語版', null]
  ],
  'gam.placement_end_reason': [
    ['MOVED', '改桌', 'Table change', 'テーブル変更', null],
    ['CORRECTED', '修正桌号', 'Table no. correction', 'テーブル番号の訂正', null],
    ['RESHELVED', '归位', 'Reshelve', '棚戻し', null],
    ['TABLE_RELEASED', '桌位释放', 'Table released', 'テーブル解放', null],
    ['MAINTENANCE', '送修', 'Sent for repair', '修理に出す', null]
  ],
  'gam.match_result': [
    ['WIN', '胜', 'Win', '勝ち', null],
    ['LOSE', '负', 'Loss', '負け', null],
    ['DRAW', '平', 'Draw', '引き分け', null],
    ['NONE', '不记', 'Not recorded', '記録しない', null]
  ],
  'gam.tag_kind': [
    ['QR', '二维码', 'QR code', 'QRコード', null],
    ['NFC', 'NFC', 'NFC', 'NFC', null],
    ['UHF', 'UHF', 'UHF', 'UHF', null]
  ],
  'gam.purchase_channel': [
    ['ONLINE', '网店', 'Online shop', 'オンラインショップ', null],
    ['STORE', '实体店', 'Physical store', '実店舗', null],
    ['CROWDFUND', '众筹', 'Crowdfunding', 'クラウドファンディング', null],
    ['SECONDHAND', '二手', 'Second-hand', '中古', null],
    ['GIFT', '赠送', 'Gift', '贈答', null],
    ['OTHER', '其他', 'Other', 'その他', null]
  ],
  'gam.maintenance_kind': [
    ['REPAIR', '修补', 'Repair', '補修', null],
    ['PARTS', '补配件', 'Replace parts', '部品補充', null],
    ['CLEAN', '清洁', 'Cleaning', '清掃', null],
    ['OTHER', '其他', 'Other', 'その他', null]
  ],
  'dat.quality_status': [
    ['OPEN', '未处理', 'Open', '未対応', 'orange'],
    ['RESOLVED', '已恢复', 'Recovered', '復旧済み', 'green'],
    ['IGNORED', '已忽略', 'Dismissed', '無視済み', 'gray']
  ],
  'dat.quality_kind': [
    ['LONG_SEAT', '计时超长', 'Timer too long', '計時が長すぎる', null],
    ['OPEN_PAST_DAY', '前一营业日未结束', 'Previous business day not closed', '前営業日が未終了', null],
    ['EVENT_FAILED', '事件投递失败', 'Event delivery failed', 'イベント配信失敗', null],
    ['JOB_FAILING', '定时任务报错', 'Scheduled job error', '定期ジョブのエラー', null],
    ['TRACK_SKEW', '埋点时钟偏差', 'Tracking clock skew', 'トラッキング時刻のずれ', null],
    ['BACKUP_STALE', '备份过期', 'Backup outdated', 'バックアップが古い', null]
  ],
  'dat.weather': [
    ['SUNNY', '晴', 'Sunny', '晴れ', null],
    ['CLOUDY', '多云 / 阴', 'Cloudy', '曇り', null],
    ['RAIN', '雨', 'Rain', '雨', null],
    ['SNOW', '雪', 'Snow', '雪', null],
    ['OTHER', '其他', 'Other', 'その他', null]
  ],
  'dat.school_kind': [
    ['TERM', '上课', 'In term', '授業期間', null],
    ['EXAM', '考试周', 'Exam week', '試験週間', null],
    ['VACATION', '假期', 'Vacation', '休暇', null]
  ],
  'dat.calendar_day_type': [
    ['WORKDAY', '工作日', 'Weekday', '平日', null],
    ['WEEKEND', '周末', 'Weekend', '週末', null],
    ['HOLIDAY', '节假日', 'Holiday', '祝日', null]
  ],
  'dat.weather_source': [
    ['MANUAL', '手工', 'Manual', '手入力', null],
    ['IMPORT', '导入', 'Import', 'インポート', null],
    ['ADAPTER', '自动', 'Auto', '自動', null]
  ],
  'dat.forecast_basis': [
    ['SAME_WEEKDAY', '同类型同星期', 'Same day type & weekday', '同じ日種別・曜日', null],
    ['SAME_TYPE', '同类型', 'Same day type', '同じ日種別', null],
    ['TYPE_ONLY', '同类型（不分校历）', 'Same day type (ignoring term calendar)', '同じ日種別（学年暦を問わない）', null],
    ['INSUFFICIENT', '数据不足', 'Not enough data', 'データ不足', null]
  ],
  'dat.metric_category': [
    ['REVENUE', '营收', 'Revenue', '売上', null],
    ['TRAFFIC', '客流与桌位', 'Traffic & tables', '客数とテーブル', null],
    ['GAMES', '桌游', 'Games', 'ボードゲーム', null],
    ['LIVE', '实时', 'Live', 'リアルタイム', null],
    ['QUALITY', '质量', 'Quality', '品質', null],
    ['OPS', '运营', 'Operations', '運営', null],
    ['MARKETING', '获客', 'Acquisition', '集客', null]
  ],
  'dat.play_slot': [
    ['AFTERNOON', '下午', 'Afternoon', '午後', null],
    ['EVENING', '晚上', 'Evening', '夜', null],
    ['NIGHT', '深夜', 'Late night', '深夜', null]
  ],
  'iot.tag_state': [
    ['UNKNOWN', '未知', 'Unknown', '不明', 'gray'],
    ['CANDIDATE', '候选', 'Candidate', '候補', 'brand'],
    ['CONFIRMED', '已确认', 'Confirmed', '確定', 'green'],
    ['UNCERTAIN', '不确定', 'Uncertain', '不確実', 'orange'],
    ['MISSING', '没读到', 'Not read', '未検出', 'red']
  ],
  'iot.suggestion_status': [
    ['OPEN', '待处理', 'Pending', '未対応', 'orange'],
    ['ACCEPTED', '已登记', 'Checked in', '登録済み', 'green'],
    ['DISMISSED', '已忽略', 'Dismissed', '無視済み', 'gray'],
    ['EXPIRED', '已过期', 'Expired', '期限切れ', 'gray']
  ],
  'iot.zone_kind': [
    ['TABLE', '桌位', 'Table', 'テーブル', null],
    ['SHELF', '货架', 'Shelf', '棚', null],
    ['OTHER', '其他', 'Other', 'その他', null]
  ],
  'agt.card_status': [
    ['PROPOSED', '待确认', 'Unconfirmed', '未確認', 'orange'],
    ['CONFIRMED', '已完成', 'Done', '完了', 'green'],
    ['CANCELLED', '已取消', 'Cancelled', 'キャンセル済み', 'gray']
  ],
  'agt.job_status': [
    ['QUEUED', '排队中', 'Queued', '待機中', 'gray'],
    ['RUNNING', '进行中', 'In progress', '進行中', 'brand'],
    ['DONE', '已完成', 'Done', '完了', 'green'],
    ['FAILED', '失败', 'Failed', '失敗', 'red'],
    ['CANCELLED', '已取消', 'Cancelled', 'キャンセル済み', 'gray']
  ],
  'agt.subject_kind': [
    ['VISITOR', '未入桌顾客', 'Customer not seated', '未着席の顧客', null],
    ['SEATED', '在桌顾客', 'Seated customer', '着席中の顧客', null],
    ['STAFF', '店员', 'Staff', 'スタッフ', null],
    ['MANAGER', '店长', 'Manager', '店長', null]
  ],
  'agt.report_kind': [
    ['OVERVIEW', '店铺状况', 'Store overview', '店舗状況', null],
    ['OPS', '运营报表', 'Operations report', '運営レポート', null],
    ['CHANNELS', '渠道报表', 'Channel report', 'チャネルレポート', null],
    ['FORECAST', '经营预测', 'Forecast', '経営予測', null],
    ['PAYBACK', '桌游回本', 'Game payback', 'ゲーム回収', null],
    ['PURCHASE', '采购建议', 'Purchase suggestions', '購入提案', null]
  ],
  'rul.level': [
    ['BEGINNER', '适合新手', 'Beginner-friendly', '初心者向け', null],
    ['MEDIUM', '中等', 'Medium', 'ふつう', null],
    ['HARD', '较难', 'Challenging', '難しめ', null]
  ],
  'rul.source_kind': [
    ['RULEBOOK', '规则书', 'Rulebook', 'ルールブック', null],
    ['GLOSSARY', '术语表', 'Glossary', '用語集', null],
    ['ERRATA', '勘误', 'Errata', '正誤表', null],
    ['FAQ', '官方 FAQ', 'Official FAQ', '公式 FAQ', null],
    ['REPLY', '官方回复', 'Official reply', '公式回答', null]
  ],
  'rul.kb_status': [
    ['DRAFT', '草稿', 'Draft', '下書き', 'orange'],
    ['PUBLISHED', '已发布', 'Published', '公開中', 'green'],
    ['RETIRED', '已退役', 'Retired', '旧版', 'gray']
  ],
  'rul.sheet_status': [
    ['DRAFT', '草稿', 'Draft', '下書き', 'orange'],
    ['PUBLISHED', '已发布', 'Published', '公開中', 'green'],
    ['REVIEW', '等待复核', 'Needs review', '要確認', 'red'],
    ['DISABLED', '已停用', 'Disabled', '停止中', 'gray'],
    ['RETIRED', '已被新版取代', 'Replaced', '旧版', 'gray']
  ],
  'rul.patch_kind': [
    ['ERRATA', '勘误', 'Errata', '正誤表', null],
    ['FAQ', '官方问答', 'Official Q&A', '公式 Q&A', null],
    ['PITFALL', '易错点', 'Common mistake', '間違えやすい点', null],
    ['UNCLEAR', '规则没写清楚', 'Unclear rule', 'ルールが不明確', null],
    ['HOUSE', '本店的约定', 'House rule', '当店の取り決め', null]
  ],
  'rul.patch_status': [
    ['AUTO', '自动核对通过', 'Auto-checked', '自動確認済み', 'brand'],
    ['STAFF', '店员已确认', 'Confirmed by staff', 'スタッフ確認済み', 'green'],
    ['UNCLEAR', '规则没写清楚', 'Unclear rule', 'ルールが不明確', 'gray'],
    ['PENDING', '待确认', 'Unconfirmed', '未確認', 'orange']
  ],
  'rul.test_kind': [
    ['PITFALL', '易错点题', 'Common mistake', '間違えやすい問題', null],
    ['NORMAL', '普通题', 'Regular', '通常の問題', null],
    ['NONE', '规则没写到的题', 'Not in the rules', 'ルールにない問題', null]
  ],
  'rul.test_grade': [
    ['RIGHT', '答对', 'Right', '正解', 'green'],
    ['WRONG', '答错或编造', 'Wrong or made up', '誤答・捏造', 'red'],
    ['MISS', '没答对', 'Not answered', '未回答', 'orange'],
    ['BROKEN', '测试出错', 'Test failed', 'テスト失敗', 'red']
  ],
  'rul.lesson_part': [
    ['GOAL', '目标', 'Goal', '目的', null],
    ['SETUP', '准备', 'Setup', '準備', null],
    ['TURN', '回合流程', 'Turn', '手番の流れ', null],
    ['ACTION', '关键行动', 'Key actions', '主なアクション', null],
    ['END', '结束和算分', 'End and scoring', '終了と得点計算', null],
    ['PITFALL', '容易玩错', 'Common mistakes', '間違えやすい点', null],
    ['ROLE', '角色', 'Role', '役割', null],
    ['DEMO', '第一回合', 'First turn', '最初の手番', null]
  ],
  'rul.lesson_stage': [
    ['OPENING', '开局前', 'Before you start', '開始前', null],
    ['LATER', '用到再看', 'When it comes up', '必要になったら', null],
    ['ROLE', '角色', 'Role', '役割', null]
  ],
  'rul.section_origin': [
    ['ORIGINAL', '原文', 'Original text', '原文', null],
    ['TRANSCRIBED', '照图转写', 'Transcribed from images', '図から書き起こし', null],
    ['EDITED', '整理过', 'Edited', '編集済み', null]
  ],
  'plt.audit_module': [
    ['iam.', '身份与员工', 'Identity & staff', 'IDとスタッフ', null],
    ['str.', '门店', 'Store', '店舗', null],
    ['ses.', '桌位会话', 'Table session', 'テーブルセッション', null],
    ['gam.', '桌游', 'Games', 'ボードゲーム', null],
    ['txn.', '交易', 'Transactions', '取引', null],
    ['mbr.', '会员', 'Member', '会員', null],
    ['rsv.', '预约拼团', 'Reservations & group play', '予約と募集卓', null],
    ['ops.', '运营', 'Operations', '運営', null],
    ['dat.', '数据', 'Data', 'データ', null],
    ['iot.', '设备', 'Devices', 'デバイス', null],
    ['rul.', '规则助手', 'Rules assistant', 'ルールアシスタント', null],
    ['agt.', '门店助手', 'Store assistant', '店舗アシスタント', null],
    ['plt.', '平台', 'Platform', 'プラットフォーム', null]
  ]
} as const
