/** 后台：设备、运营（登记、模板、工作量）、数据质量、系统页（S22） */
import type { Dict } from '@boardgame/i18n'

const dict: Dict = {
  // 标点与单位
  '、': [', ', '、'],
  '，': [', ', '、'],
  '；': ['; ', '；'],
  '秒': ['s', '秒'],
  '次': ['times', '回'],
  '天': ['days', '日'],
  '{{n}} 分钟': ['{{n}} min', '{{n}}分'],
  '{{n}} 小时': ['{{n}} h', '{{n}}時間'],
  '{{count}} 人': [{ one: '{{count}} person', other: '{{count}} people' }, '{{count}}人'],

  // 设备
  '设备与端口': ['Devices & ports', 'デバイスとポート'],
  '标签': ['Tags', 'タグ'],
  '建议': ['Suggestions', '提案'],
  '统计': ['Stats', '統計'],
  '登记设备': ['Add device', 'デバイス登録'],
  '编辑设备': ['Edit device', 'デバイス編集'],
  '新建区域': ['New zone', 'エリア作成'],
  '编辑区域': ['Edit zone', 'エリア編集'],
  '每台读写器一条档案；天线端口对应一个识别区域。设备离线只会生成异常提醒，不会改变任何在桌记录。': [
    'One record per reader; each antenna port maps to a detection zone. A device going offline only raises an exception alert and never changes any on-table records.',
    'リーダー1台につき1件の台帳を持ち、アンテナポートは検知エリアに対応します。デバイスがオフラインになると異常通知のみ発生し、卓上記録は変更されません。'
  ],
  '还没有设备': ['No devices yet', 'デバイスはまだありません'],
  '在线': ['Online', 'オンライン'],
  '离线': ['Offline', 'オフライン'],
  '未连接': ['Never connected', '未接続'],
  '最后上报': ['Last report', '最終受信'],
  '天线端口': ['Antenna ports', 'アンテナポート'],
  '未配置': ['Not set', '未設定'],
  '端口': ['Ports', 'ポート'],
  '换密钥': ['Rotate key', 'キー再発行'],
  '换新密钥后旧密钥立即失效，网关要同步改配置。继续？': [
    'The old key stops working immediately after rotation, so update the gateway config too. Continue?',
    'キーを再発行すると古いキーはすぐに無効になります。ゲートウェイの設定も更新してください。続行しますか？'
  ],
  '编号，例如 DEV-R001': ['Code, e.g. DEV-R001', 'コード（例：DEV-R001）'],
  '名称，例如 一号读写器': ['Name, e.g. Reader 1', '名称（例：リーダー1号）'],
  '停用后上报会被拒绝，也不再检查离线。': [
    'Reports are rejected once disabled, and offline checks stop.',
    '停止すると受信は拒否され、オフライン検知も行われません。'
  ],
  '天线端口 · {{code}}': ['Antenna ports · {{code}}', 'アンテナポート · {{code}}'],
  '端口号': ['Port no.', 'ポート番号'],
  '识别区域': ['Detection zone', '検知エリア'],
  '加一个端口': ['Add port', 'ポートを追加'],
  '没配置的端口上报的读数会被丢弃并计数。': [
    'Reads from unconfigured ports are discarded and counted.',
    '未設定のポートからの読み取りは破棄され、件数のみ記録されます。'
  ],
  '设备 {{code}} 的密钥': ['Key for device {{code}}', 'デバイス {{code}} のキー'],
  '我已记下': ['I have noted it', '控えました'],
  '密钥只显示这一次，关闭后无法再查看；丢了只能换新密钥。请填到网关的配置里（请求头 X-Device-Key）。': [
    'The key is shown only once and cannot be viewed after closing; if lost, you must issue a new one. Put it in the gateway config (request header X-Device-Key).',
    'キーは一度しか表示されず、閉じると再表示できません。紛失した場合は再発行が必要です。ゲートウェイの設定（リクエストヘッダー X-Device-Key）に入力してください。'
  ],
  '已换新密钥，旧密钥立即失效': ['Key rotated. The old key is now invalid.', 'キーを再発行しました。古いキーは無効です。'],
  '桌位区域关联一张桌；只有桌位区域的确认结果会生成登记建议。': [
    'A table zone is linked to one table; only confirmed results from table zones create check-in suggestions.',
    'テーブルエリアは1卓に紐付きます。着席登録の提案が生成されるのは、テーブルエリアで確定した結果だけです。'
  ],
  '还没有区域': ['No zones yet', 'エリアはまだありません'],
  '编号，例如 Z-T001': ['Code, e.g. Z-T001', 'コード（例：Z-T001）'],
  '名称，例如 一号桌桌面': ['Name, e.g. Table 1 surface', '名称（例：1番テーブル天板）'],
  '关联桌': ['Linked table', '紐付きテーブル'],
  '关联的桌': ['Linked table', '紐付けるテーブル'],
  '推断结果只是观测：不改在桌记录、库存状态和计费。没读到不等于离开，更不会解绑。每 5 秒刷新。': [
    'Inference is observation only: it never changes on-table records, copy status or billing. Not being read does not mean left, and never unlinks. Refreshes every 5 s.',
    '推定結果は観測のみで、卓上記録・在庫ステータス・課金は変更しません。読み取れないことは退席を意味せず、紐付けも解除しません。5秒ごとに更新します。'
  ],
  '还没有读到已登记的 UHF 标签': ['No registered UHF tags read yet', '登録済みのUHFタグはまだ読み取られていません'],
  '实体': ['Copy', '実物'],
  '推断': ['Inferred', '推定'],
  '最后读到': ['Last read', '最終読み取り'],
  '最近窗口读数': ['Recent window reads', '直近ウィンドウの読み取り'],
  '未知': ['Unknown', '不明'],
  '候选': ['Candidate', '候補'],
  '不确定': ['Uncertain', '不確実'],
  '没读到': ['Not read', '未検出'],
  '已登记': ['Checked in', '登録済み'],
  '已忽略': ['Dismissed', '無視済み'],
  '已过期': ['Expired', '期限切れ'],
  '{{zone}} {{reads}} 次 {{rssi}} dBm': ['{{zone}} {{reads}} reads {{rssi}} dBm', '{{zone}} {{reads}}回 {{rssi}} dBm'],
  '影子模式：系统只给建议，核对桌上确实是这盒后再点「登记」；登记走和手工一样的在桌登记校验。': [
    'Shadow mode: the system only suggests. Confirm the box is really on the table, then tap “Register”; registration uses the same checks as manual on-table registration.',
    'シャドーモードではシステムは提案のみ行います。卓上にそのゲームがあることを確認してから「登録」を押してください。登録は手動の卓上登録と同じ検証を通ります。'
  ],
  '没有建议': ['No suggestions', '提案はありません'],
  '建议桌': ['Table', '提案テーブル'],
  '依据': ['Evidence', '根拠'],
  '确认 {{copy}} 就在 {{table}} 桌上？': ['Confirm {{copy}} is on table {{table}}?', '{{copy}} は {{table}} 卓にありますか？'],
  '登记': ['Register', '登録'],
  '忽略': ['Dismiss', '無視'],
  '结果': ['Result', '結果'],
  '（误读）': [' (misread)', '（誤読）'],
  '忽略这条建议': ['Dismiss this suggestion', 'この提案を無視'],
  '原因（必填），例如 盒子其实在隔壁桌': ['Reason (required), e.g. the box is actually on the next table', '理由（必須）。例：ゲームは隣のテーブルにあった'],
  '识别错了（计入误读率）': ['Misread (counts toward misread rate)', '誤認識（誤読率に計上）'],
  '已登记在桌': ['Registered on table', '卓上に登録しました'],
  '其中误读': ['Of which misread', 'うち誤読'],
  '过期': ['Expired', '期限切れ'],
  '采纳率': ['Acceptance rate', '採用率'],
  '采纳率 = 已登记 ÷（已登记 + 已忽略），过期的不计入；用来判断能否进入下一阶段（自动绑定需另行决定）。': [
    'Acceptance rate = registered ÷ (registered + dismissed); expired ones are excluded. Used to decide whether to move to the next stage (auto-linking is a separate decision).',
    '採用率 = 登録 ÷（登録 + 無視）。期限切れは含みません。次の段階に進めるかの判断に使います（自動紐付けは別途判断）。'
  ],
  '统计窗口': ['Stats window', '集計ウィンドウ'],
  '窗口内最少读到': ['Min reads in window', 'ウィンドウ内の最少読み取り'],
  '领先相邻区域至少': ['Lead over adjacent zone at least', '隣接エリアとの差（最小）'],
  '候选稳定多久确认': ['Candidate stable before confirm', '候補が安定して確定するまで'],
  '多久没读到算没读到': ['Time without reads counted as not read', '未検出とみなすまでの時間'],
  '建议多久没处理过期': ['Suggestion expires after', '提案の有効期限'],
  '设备多久没上报算离线': ['Time without reports counted as offline', 'オフラインとみなすまでの時間'],
  '原始读数保留': ['Raw reads kept for', '生データの保存期間'],
  '阈值是占位默认值（open-questions），要用两桌实测数据校准。改动只影响之后的推断，不回算历史。': [
    'Thresholds are placeholder defaults (open-questions) and should be calibrated with real two-table measurements. Changes affect later inference only; history is not recalculated.',
    'しきい値は仮のデフォルト値（open-questions）で、2卓の実測データで調整が必要です。変更は以降の推定にのみ影響し、過去分は再計算されません。'
  ],
  '影子模式建议': ['Shadow-mode suggestions', 'シャドーモードの提案'],
  '关闭后照常推断，但不生成登记建议。': [
    'When off, inference continues but no check-in suggestions are created.',
    'オフにしても推定は続けますが、着席登録の提案は生成されません。'
  ],
  '保存设置': ['Save settings', '設定を保存'],

  // 运营：登记、模板、工作量
  '运营分析 · 登记': ['Analytics · Registrations', '運営分析 · 登録'],
  '满桌被拒人数': ['Turned away (full)', '満席でお断りした人数'],
  '想玩但没有的桌游': ['Wanted games not in stock', '遊びたいが無いゲーム'],
  '流失原因': ['Churn reasons', '離脱理由'],
  '没有': ['None', 'なし'],
  '内容': ['Details', '内容'],
  '来源': ['Source', '経路'],
  '流失：{{reason}}': ['Churn: {{reason}}', '離脱：{{reason}}'],
  '顾客点“想玩”': ['Customer tapped “Want to play”', 'お客様が「遊びたい」をタップ'],
  '流失原因只由店员登记，不关联顾客；顾客点“想玩”只在没有在架库存时记录，同一天同一款只记一次。': [
    'Churn reasons are logged by staff only and not linked to customers; “Want to play” taps are recorded only when no copy is on the shelf, once per title per day.',
    '離脱理由はスタッフのみが登録し、お客様とは紐付けません。「遊びたい」のタップは棚に在庫がない場合のみ、同じ日の同じタイトルにつき1回記録されます。'
  ],
  '模板 · 检查清单': ['Templates · Checklists', 'テンプレート · チェックリスト'],
  '新建清单': ['New checklist', 'チェックリスト作成'],
  '编辑清单': ['Edit checklist', 'チェックリスト編集'],
  '店员在小程序「每日检查」逐项勾选；当天已开始的清单不受修改影响。': [
    'Staff tick items one by one in the mini program’s “Daily checks”; lists already started today are not affected by edits.',
    'スタッフはミニプログラムの「毎日の点検」で項目を順にチェックします。当日すでに開始したリストは変更の影響を受けません。'
  ],
  '类别': ['Category', 'カテゴリ'],
  '条目': ['Items', '項目'],
  '更新': ['Updated', '更新日時'],
  '名称（最多 30 字）': ['Name (max 30 chars)', '名称（30文字まで）'],
  '第 {{n}} 条（最多 60 字）': ['Item {{n}} (max 60 chars)', '{{n}}件目（60文字まで）'],
  '加一条': ['Add item', '項目を追加'],
  '完成工单': ['Tickets done', '完了依頼数'],
  '按类型': ['By type', '種類別'],
  '平均处理（分钟）': ['Avg handling (min)', '平均対応時間（分）'],
  '教学（次 / 人 / 分钟）': ['Teaching (times / people / min)', 'ルール説明（回 / 人 / 分）'],
  '教过的作品': ['Titles taught', '説明したタイトル'],
  '检查勾选': ['Checks ticked', 'チェック数'],
  '交班 / 接班': ['Handed over / taken', '引き継ぎ / 受け取り'],
  '教学不收费，只记工作量；处理时长 = 完成 − 领取。': [
    'Teaching is free and only counted as workload; handling time = completed − claimed.',
    'ルール説明は無料で、作業量としてのみ記録します。対応時間 = 完了 − 受付。'
  ],

  // 数据质量
  '计时超长': ['Timer too long', '計時が長すぎる'],
  '前一营业日未结束': ['Previous business day not closed', '前営業日が未終了'],
  '事件投递失败': ['Event delivery failed', 'イベント配信失敗'],
  '定时任务报错': ['Scheduled job error', '定期ジョブのエラー'],
  '埋点时钟偏差': ['Tracking clock skew', 'トラッキング時刻のずれ'],
  '备份过期': ['Backup outdated', 'バックアップが古い'],
  '未处理': ['Open', '未対応'],
  '已恢复': ['Recovered', '復旧済み'],
  '玩家 …{{id}} 计时 {{hours}} 小时': ['Player …{{id}} timer {{hours}} h', 'プレイヤー …{{id}} 計時 {{hours}}時間'],
  '玩家 …{{id}} 到下一个营业日还没结账': ['Player …{{id}} not checked out by the next business day', 'プレイヤー …{{id}} は翌営業日まで未会計'],
  '{{type}} 投递 {{n}} 次失败': [{ one: '{{type}} failed {{n}} delivery', other: '{{type}} failed {{n}} deliveries' }, '{{type}} の配信が{{n}}回失敗'],
  '任务 {{id}} 最近一次执行报错（详情看服务器日志）': [
    'Job {{id}} failed on its last run (see server logs for details)',
    'ジョブ {{id}} の直近の実行でエラー（詳細はサーバーログを参照）'
  ],
  '{{skewed}} / {{events}} 条埋点手机时间不准': ['{{skewed}} / {{events}} tracking events with inaccurate phone time', '{{skewed}} / {{events}}件のトラッキングで端末時刻にずれ'],
  '最新备份 {{time}}': ['Latest backup {{time}}', '最新バックアップ {{time}}'],
  '备份目录里没有备份': ['No backups in the backup folder', 'バックアップフォルダにバックアップがありません'],
  '每日采集覆盖率': ['Daily collection coverage', '日次データ収集カバー率'],
  '绑定率': ['Link rate', '紐付け率'],
  '修正率': ['Correction rate', '修正率'],
  '未结束': ['Unfinished', '未終了'],
  '在桌覆盖率': ['On-table coverage', '卓上カバー率'],
  '埋点': ['Tracking', 'トラッキング'],
  '时钟偏差': ['Clock skew', '時刻のずれ'],
  '待处理问题': ['Open issues', '未対応の問題'],
  '“—”表示当天没有可计算的记录（缺失不等于 0）。在桌覆盖率 = 有在桌记录的开台 ÷ 开台；时钟偏差 = 手机时间与服务器相差超过 7 天、改用服务器时间的埋点比例。': [
    '“—” means no records could be computed that day (missing is not 0). On-table coverage = sessions with on-table records ÷ sessions; clock skew = share of tracking events whose phone time differed from the server by over 7 days and fell back to server time.',
    '「—」はその日に計算できる記録がないことを示します（欠損は0ではありません）。卓上カバー率 = 卓上記録のある開卓 ÷ 開卓。時刻のずれ = 端末時刻とサーバーが7日以上ずれ、サーバー時刻に切り替えたトラッキングの割合。'
  ],
  '质量问题': ['Quality issues', '品質の問題'],
  '全部状态': ['All statuses', 'すべてのステータス'],
  '全部种类': ['All kinds', 'すべての種類'],
  '没有问题': ['No issues', '問題はありません'],
  '种类': ['Kind', '種類'],
  '首次发现': ['First seen', '初回検知'],
  '{{time}} 恢复': ['Recovered {{time}}', '{{time}} 復旧'],
  '每小时自动检查最近 7 个营业日；条件消失的问题自动变为已恢复，再次出现时重新打开；忽略的不再提醒。': [
    'Checked automatically every hour over the last 7 business days; issues whose condition clears become Recovered, reopen if they recur, and dismissed ones no longer alert.',
    '直近7営業日を毎時自動でチェックします。条件が解消した問題は自動的に復旧済みになり、再発すると再度開きます。無視した問題は通知されません。'
  ],
  '忽略：{{kind}}': ['Dismiss: {{kind}}', '無視：{{kind}}'],
  '原因（必填，记入审计）': ['Reason (required, goes to audit log)', '理由（必須・監査ログに記録）'],
  '检查阈值': ['Check thresholds', '点検しきい値'],
  '计时超过': ['Timer over', '計時が'],
  '小时算超长；埋点时钟偏差超过': ['hours counts as too long; tracking clock skew over', '時間を超えると長すぎと判定。トラッキング時刻のずれが'],
  '%（当天至少 20 条）报警；最新备份超过': ['% (at least 20 that day) triggers an alert; latest backup older than', '%を超えると警告（当日20件以上）。最新バックアップが'],
  '小时算过期。': ['hours counts as outdated.', '時間より古いと期限切れと判定。'],

  // 系统
  '玩家明细': ['Player details', 'プレイヤー明細'],
  '营业日、桌号、开始、截止、时长、是否绑定': ['Business day, table no., start, end, duration, linked or not', '営業日、テーブル番号、開始、終了、時間、紐付け有無'],
  '订单号、来源、状态、金额（元）': ['Order no., source, status, amount (CNY)', '注文番号、経路、ステータス、金額（元）'],
  '作品、库存编号、开始、结束': ['Title, copy code, start, end', 'タイトル、在庫コード、開始、終了'],
  '业务事件': ['Business events', '業務イベント'],
  '事件类型、时间、内容（只含业务 ID）': ['Event type, time, content (business IDs only)', 'イベント種別、時刻、内容（業務IDのみ）'],
  '在桌记录': ['On-table records', '卓上記録'],
  '导出失败（{{status}}）': ['Export failed ({{status}})', 'エクスポートに失敗しました（{{status}}）'],
  '数据导出': ['Data export', 'データエクスポート'],
  '导出 CSV': ['Export CSV', 'CSVエクスポート'],
  '按营业日；文件是 UTF-8 编码，Excel 可直接打开。不含昵称、手机号、会员编号等个人资料；每次导出都记入审计。': [
    'By business day; the file is UTF-8 and opens directly in Excel. It contains no personal data such as nicknames, phone numbers or member IDs; every export is logged for audit.',
    '営業日単位。ファイルはUTF-8で、Excelでそのまま開けます。ニックネーム・電話番号・会員番号などの個人情報は含まれず、エクスポートはすべて監査ログに記録されます。'
  ],
  '日期范围最长 {{count}} 天，已自动调整结束日期': [
    { one: 'The date range can be at most {{count}} day; the end date was adjusted.', other: 'The date range can be at most {{count}} days; the end date was adjusted.' },
    '日付範囲は最長{{count}}日です。終了日を自動調整しました。'
  ],
  '按营业日，最长 {{count}} 天；文件是 UTF-8 编码，Excel 可直接打开。不含昵称、手机号、会员编号等个人资料；每次导出都记入审计。': [
    {
      one: 'By business day, up to {{count}} day; the file is UTF-8 and opens directly in Excel. It contains no personal data such as nicknames, phone numbers or member IDs; every export is logged for audit.',
      other: 'By business day, up to {{count}} days; the file is UTF-8 and opens directly in Excel. It contains no personal data such as nicknames, phone numbers or member IDs; every export is logged for audit.'
    },
    '営業日単位で最長{{count}}日分。ファイルはUTF-8で、Excelでそのまま開けます。ニックネーム・電話番号・会員番号などの個人情報は含まれず、エクスポートはすべて監査ログに記録されます。'
  ],
  '导出、数据质量、预测的日期范围最长': ['Longest date range for exports, data quality and forecast:', 'エクスポート・データ品質・予測の日付範囲の上限：'],
  '天（1~92）；渠道码在顾客手机上保留': ['days (1–92); channel codes are kept on the customer’s phone for', '日（1〜92）。チャネルコードをお客様のスマホに保存する期間：'],
  '天（1~30）；外部因素报表最长': ['days (1–30); the external-factors report spans at most', '日（1〜30）。外部要因レポートの最長期間：'],
  '天（1~731）。同一份设置，用上面的“保存”。': ['days (1–731). Same settings as above; use the Save button above.', '日（1〜731）。上と同じ設定です。上の「保存」で保存します。'],
  '数据库备份': ['Database backups', 'データベースバックアップ'],
  '未配置备份目录（本机开发环境用 make backup 手动备份）。': [
    'Backup folder not configured (in local dev, back up manually with make backup).',
    'バックアップフォルダが未設定です（ローカル開発環境では make backup で手動バックアップします）。'
  ],
  '还没有备份': ['No backups yet', 'バックアップはまだありません'],
  '文件': ['File', 'ファイル'],
  '大小': ['Size', 'サイズ'],
  '完整环境每天自动备份一次，保留最新 14 份（BACKUP_INTERVAL_HOURS、BACKUP_KEEP 可改）；超过 {{hours}} 小时没有新备份会在 M-11 数据质量里报警。恢复只能在服务器上做：恢复演练 make restore-drill（恢复到临时库并核验），覆盖正在用的库 scripts/restore.sh 备份文件 --into-live。备份含个人资料，不要拷贝到不受控的地方。': [
    { by: 'hours', one: 'The full environment backs up once a day and keeps the latest 14 (configurable via BACKUP_INTERVAL_HOURS and BACKUP_KEEP); if there is no new backup for over {{hours}} hour, M-11 Data quality raises an alert. Restoring can only be done on the server: run make restore-drill for a drill (restores to a temp database and verifies), or scripts/restore.sh <backup file> --into-live to overwrite the live database. Backups contain personal data; do not copy them to uncontrolled places.', other: 'The full environment backs up once a day and keeps the latest 14 (configurable via BACKUP_INTERVAL_HOURS and BACKUP_KEEP); if there is no new backup for over {{hours}} hours, M-11 Data quality raises an alert. Restoring can only be done on the server: run make restore-drill for a drill (restores to a temp database and verifies), or scripts/restore.sh <backup file> --into-live to overwrite the live database. Backups contain personal data; do not copy them to uncontrolled places.' },
    '本番相当の環境では1日1回自動でバックアップし、最新14件を保持します（BACKUP_INTERVAL_HOURS、BACKUP_KEEP で変更可）。{{hours}}時間以上新しいバックアップがないと、M-11 データ品質で警告します。復元はサーバー上でのみ可能です。復元訓練は make restore-drill（一時DBに復元して検証）、稼働中のDBを上書きする場合は scripts/restore.sh バックアップファイル --into-live を使います。バックアップには個人情報が含まれるため、管理外の場所にコピーしないでください。'
  ],
  '系统状态': ['System status', 'システム状態'],
  '运行环境': ['Environment', '実行環境'],
  '数据库迁移': ['DB migration', 'DBマイグレーション'],
  '服务器时间': ['Server time', 'サーバー時刻'],
  '模拟实现': ['Mock', 'モック'],
  '事件投递：待投递 {{pending}} 条': ['Event delivery: {{pending}} pending', 'イベント配信：配信待ち {{pending}} 件'],
  '（最早 {{time}}）': [' (oldest {{time}})', '（最古 {{time}}）'],
  '，已放弃 {{failed}} 条': [', {{failed}} given up', '、断念 {{failed}} 件'],
  '重新投递已放弃的事件': ['Redeliver given-up events', '断念したイベントを再配信'],
  '定时任务': ['Scheduled jobs', '定期ジョブ'],
  '周期': ['Interval', '周期'],
  '上次开始': ['Last started', '前回開始'],
  '上次结束': ['Last finished', '前回終了'],
  '未运行': ['Not run', '未実行'],
  '报错': ['Error', 'エラー'],
  '正常': ['OK', '正常'],
  '错误详情只在服务器日志里查看（不在页面上显示，避免泄露数据）。': [
    'Error details are only in the server logs (not shown on this page, to avoid leaking data).',
    'エラーの詳細はサーバーログでのみ確認できます（データ漏えいを防ぐため、画面には表示しません）。'
  ],
  '重新投递': ['Redeliver', '再配信'],
  '已经成功的订阅者不会重复执行。请先确认导致失败的问题已经修好。': [
    'Subscribers that already succeeded will not run again. First make sure the cause of the failure has been fixed.',
    '成功済みの購読者は再実行されません。まず失敗の原因が解消されていることを確認してください。'
  ],
  '已重新投递 {{n}} 条': [{ one: 'Redelivered {{n}} event', other: 'Redelivered {{n}} events' }, '{{n}}件を再配信しました'],
  '设置入口': ['Settings shortcuts', '設定への入口'],
  '门店信息、营业时间、地图（M-04）': ['Store info, hours, map (M-04)', '店舗情報、営業時間、マップ（M-04）'],
  '价格、会员、活动与规则（M-06）': ['Pricing, members, events and rules (M-06)', '料金、会員、イベントとルール（M-06）'],
  '数据质量阈值（M-11）': ['Data quality thresholds (M-11)', 'データ品質しきい値（M-11）'],
  '员工与权限（M-09）': ['Staff and permissions (M-09)', 'スタッフと権限（M-09）'],
  '没有数据导出权限': ['You do not have permission to export data', 'データエクスポートの権限がありません']
}
export default dict
