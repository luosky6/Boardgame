import type { Dict } from '@boardgame/i18n'

/** S27d 店长工作台（/admin/agent）和顶栏入口 */
const dict: Dict = {
  助手工作台: ['Assistant workbench', 'アシスタント ワークベンチ'],
  返回后台: ['Back to admin', '管理画面に戻る'],
  没有使用助手工作台的权限: ['You do not have access to the assistant workbench', 'アシスタント ワークベンチを使う権限がありません'],
  新建会话: ['New chat', '新しい会話'],
  新会话: ['New chat', '新しい会話'],
  搜索会话标题: ['Search chat titles', '会話タイトルを検索'],
  更早: ['Earlier', 'それ以前'],
  '最近 7 天': ['Last 7 days', '過去 7 日'],
  '回答中…': ['Answering…', '回答中…'],
  '{{n}} 张待确认': ['{{n}} to confirm', '確認待ち {{n}} 件'],
  改名: ['Rename', '名前を変更'],
  归档: ['Archive', 'アーカイブ'],
  取消归档: ['Unarchive', 'アーカイブ解除'],
  没有归档的会话: ['No archived chats', 'アーカイブした会話はありません'],
  查看已归档: ['View archived', 'アーカイブを表示'],
  返回会话列表: ['Back to chats', '会話一覧に戻る'],
  会话名称: ['Chat name', '会話の名前'],
  '删除会话"{{title}}"？对话和上传的文件都会删除': [
    'Delete chat "{{title}}"? Its messages and uploaded files will be deleted',
    '会話「{{title}}」を削除しますか？会話とアップロードしたファイルも削除されます'
  ],
  没有找到: ['Nothing found', '見つかりません'],
  '还没有会话，直接在右边提问即可': ['No chats yet — just ask on the right', 'まだ会話がありません。右側でそのまま質問できます'],
  后台任务: ['Background tasks', 'バックグラウンドタスク'],
  '后台任务 {{n}} 个进行中': ['{{n}} background task(s) running', 'バックグラウンドタスク {{n}} 件実行中'],
  '{{n}} 个后台任务已结束，点这里查看': ['{{n}} background task(s) finished — click to view', 'バックグラウンドタスク {{n}} 件が終了しました。ここをクリックして確認'],
  面板: ['Panel', 'パネル'],
  收起面板: ['Close panel', 'パネルを閉じる'],
  任务与文件: ['Tasks & files', 'タスクとファイル'],
  '这个会话正在另一个窗口使用，这里只读。': ['This chat is open in another window; read-only here.', 'この会話は別のウィンドウで使用中のため、ここでは閲覧のみです。'],
  在这里继续: ['Continue here', 'ここで続ける'],
  '可以问经营情况、让助手改设置、处理待办': [
    'Ask about the business, have the assistant change settings or handle to-dos',
    '経営状況を質問したり、設定の変更や対応待ちの処理を頼んだりできます'
  ],
  '例如："这周生意怎么样，和上周比"、"把基础查询的推荐数改成 5"、"做一份上个月的经营小结"': [
    'e.g. "How was business this week vs last week", "Set the basic query recommendation count to 5", "Make a summary for last month"',
    '例：「今週の売上は先週と比べてどう？」「基本検索のおすすめ数を 5 にして」「先月の経営まとめを作って」'
  ],
  '思考中…': ['Thinking…', '考え中…'],
  '正在停止…': ['Stopping…', '停止しています…'],
  '继续问，或者让助手改设置、处理待办…（Shift + Enter 换行）': [
    'Ask more, or have the assistant change settings or handle to-dos… (Shift + Enter for a new line)',
    '続けて質問、または設定変更や対応待ちの処理を依頼…（Shift + Enter で改行）'
  ],
  上传文件: ['Upload file', 'ファイルをアップロード'],
  '已上传 {{name}}': ['Uploaded {{name}}', '{{name}} をアップロードしました'],
  '已用 {{s}} 秒': ['{{s}} s elapsed', '{{s}} 秒経過'],
  '上一轮 {{a}} · ': ['Last question {{a}} · ', '前回 {{a}} · '],
  '今天 {{a}}': ['Today {{a}}', '今日 {{a}}'],
  停止: ['Stop', '停止'],
  '回答由 AI 生成，数字以后台报表为准；改数据都要你点确认': [
    'Answers are AI-generated; the admin reports are authoritative. Any data change needs your confirmation',
    '回答は AI が生成したものです。数値は管理画面のレポートが正です。データの変更には必ずあなたの確認が必要です'
  ],
  '结果 {{n}}': ['Result {{n}}', '結果 {{n}}'],
  在面板打开: ['Open in panel', 'パネルで開く'],
  卡片: ['Card', 'カード'],
  本会话还没有分析结果: ['No analysis results in this chat yet', 'この会話にはまだ分析結果がありません'],
  本会话没有待确认的卡片: ['No cards in this chat', 'この会話には確認カードがありません'],
  '还没有后台任务；可以让助手"做一份上个月的经营小结"': [
    'No background tasks yet; try asking the assistant to "make a summary for last month"',
    'まだバックグラウンドタスクはありません。アシスタントに「先月の経営まとめを作って」と頼めます'
  ],
  '单个 ≤ 50 MB，保留 180 天': ['Max 50 MB each, kept for 180 days', '1 ファイル 50 MB まで、180 日間保存'],
  排队中: ['Queued', '待機中'],
  等待开始: ['Waiting to start', '開始待ち'],
  关掉页面也会继续: ['Continues even if you close the page', 'ページを閉じても続行します'],
  取消任务: ['Cancel task', 'タスクを取り消す'],
  '失败原因：{{why}}': ['Failed: {{why}}', '失敗の理由：{{why}}'],
  重试: ['Retry', '再試行'],
  打开结果: ['Open result', '結果を開く'],
  收起结果: ['Hide result', '結果を閉じる'],
  超过时间上限: ['Exceeded the time limit', '時間の上限を超えました'],
  '服务重启了 3 次都没跑完': ['Did not finish after 3 server restarts', 'サーバーが 3 回再起動しても完了しませんでした'],
  出错了: ['Something went wrong', 'エラーが発生しました'],
  用户停止: ['Stopped by user', 'ユーザーが停止'],

  // 步骤
  参数: ['Arguments', '引数'],
  '{{s}} 秒': ['{{s}} s', '{{s}} 秒'],
  查空桌: ['Check free tables', '空席を確認'],
  查营业时间: ['Check opening hours', '営業時間を確認'],
  查价格: ['Check prices', '料金を確認'],
  查桌游详情: ['Check game details', 'ゲーム詳細を確認'],
  查桌况: ['Check tables', 'テーブル状況を確認'],
  查桌游位置: ['Locate a game', 'ゲームの場所を確認'],
  查待领取工单: ['Check open tickets', '未対応チケットを確認'],
  查待归位: ['Check games to reshelve', '棚戻し待ちを確認'],
  '出卡片：领取工单': ['Card: claim ticket', 'カード：チケット引き受け'],
  '出卡片：登记归位': ['Card: mark reshelved', 'カード：棚戻し登録'],
  查店铺状况: ['Check store overview', '店舗状況を確認'],
  查运营报表: ['Check operations report', '運営レポートを確認'],
  查渠道报表: ['Check channel report', 'チャネルレポートを確認'],
  查经营预测: ['Check business forecast', '経営予測を確認'],
  查桌游回本: ['Check game payback', 'ゲームの回収状況を確認'],
  查采购建议: ['Check purchase advice', '購入アドバイスを確認'],
  读设置: ['Read settings', '設定を読む'],
  '出卡片：改设置': ['Card: change settings', 'カード：設定変更'],
  读价格版本: ['Read price versions', '料金バージョンを読む'],
  '出卡片：价格草稿': ['Card: price draft', 'カード：料金の下書き'],
  查预约: ['Check reservations', '予約を確認'],
  查异常: ['Check exceptions', '異常を確認'],
  查审计记录: ['Check audit log', '監査ログを確認'],
  '出卡片：指派工单': ['Card: assign ticket', 'カード：チケット割り当て'],
  '出卡片：完成工单': ['Card: complete ticket', 'カード：チケット完了'],
  '出卡片：关闭异常': ['Card: close exception', 'カード：異常をクローズ'],
  给页面入口: ['Give a page link', 'ページへのリンクを提示'],
  查上传的文件: ['Check uploaded files', 'アップロードしたファイルを確認'],
  开始后台任务: ['Start background task', 'バックグラウンドタスクを開始'],

  // 结果
  每天人次: ['Visits per day', '日別の来店数'],
  '上期 {{v}}': ['Previous {{v}}', '前期 {{v}}'],
  '{{v}} 对比上期': ['{{v}} vs previous', '前期比 {{v}}'],
  没有来源: ['No source', '流入元なし'],
  渠道数: ['Channels', 'チャネル数'],
  运营报表: ['Operations report', '運営レポート'],
  打开: ['Opens', '起動'],
  新建: ['Created', '作成'],
  '平均等待（分钟）': ['Avg wait (min)', '平均待ち時間（分）'],
  上桌次数: ['Times played', 'プレイ回数'],
  营业: ['Open', '営業'],
  成本: ['Cost', 'コスト'],
  '请核对：': ['Please check: ', 'ご確認ください：'],
  '有 {{n}} 个数字在报表里找不到（{{list}}），以后台报表为准': [
    '{{n}} number(s) were not found in the reports ({{list}}); the admin reports are authoritative',
    '{{n}} 個の数値がレポートに見つかりません（{{list}}）。管理画面のレポートを正としてください'
  ],

  // 卡片
  修改设置: ['Change settings', '設定を変更'],
  关闭异常: ['Close exception', '異常をクローズ'],
  领取工单: ['Claim ticket', 'チケットを引き受ける'],
  登记归位: ['Mark reshelved', '棚戻しを登録'],
  叫店员: ['Call staff', 'スタッフ呼び出し'],
  讲规则: ['Explain rules', 'ルール説明'],
  清理桌面: ['Clean table', 'テーブル片付け'],
  已等待: ['Waiting', '待ち時間'],
  '待确认 · 还剩 {{n}} 分钟': ['To confirm · {{n}} min left', '確認待ち · 残り {{n}} 分'],
  设置已被改过: ['Settings changed', '設定が変更済み'],
  '设置在卡片生成后被改过，请重新问一次生成新卡片': [
    'The settings changed after this card was made; ask again to get a new card',
    'カード作成後に設定が変更されました。もう一度質問して新しいカードを作ってください'
  ],
  执行失败: ['Failed', '実行に失敗'],
  '执行中…': ['Running…', '実行中…'],
  到后台页面操作: ['Do this on the admin page', '管理画面で操作'],
  '草稿名称：{{name}}': ['Draft name: {{name}}', '下書き名：{{name}}'],
  '（基于现行版本"{{base}}"）': [' (based on the current version "{{base}}")', '（現行バージョン「{{base}}」をもとに）'],
  '只保存为草稿，现行价格不变；发布要到价格版本页面。': [
    'Saved as a draft only; current prices stay the same. Publish it on the price versions page.',
    '下書きとして保存するだけで、現行料金は変わりません。公開は料金バージョンのページで行います。'
  ],
  '确认后调用"{{label}}"原有的保存接口，审计里注明来自助手工作台。': [
    'On confirm, the existing save endpoint for "{{label}}" is called; the audit log notes it came from the assistant workbench.',
    '確認すると「{{label}}」の既存の保存処理を呼び出し、監査ログにアシスタント ワークベンチからの操作と記録されます。'
  ],

  // M-06 门店助手设置：工作台的工具开关
  '工作台：读设置': ['Workbench: read settings', 'ワークベンチ：設定を読む'],
  '工作台：改设置卡片': ['Workbench: settings change card', 'ワークベンチ：設定変更カード'],
  '工作台：读价格版本': ['Workbench: read price versions', 'ワークベンチ：料金バージョンを読む'],
  '工作台：价格草稿卡片': ['Workbench: price draft card', 'ワークベンチ：料金下書きカード'],
  '工作台：查预约': ['Workbench: reservations', 'ワークベンチ：予約'],
  '工作台：查异常': ['Workbench: exceptions', 'ワークベンチ：異常'],
  '工作台：查审计记录': ['Workbench: audit log', 'ワークベンチ：監査ログ'],
  '工作台：指派工单卡片': ['Workbench: assign ticket card', 'ワークベンチ：チケット割り当てカード'],
  '工作台：完成工单卡片': ['Workbench: complete ticket card', 'ワークベンチ：チケット完了カード'],
  '工作台：关闭异常卡片': ['Workbench: close exception card', 'ワークベンチ：異常クローズカード'],
  '工作台：后台页面入口': ['Workbench: admin page links', 'ワークベンチ：管理画面へのリンク'],
  '工作台：查上传的文件': ['Workbench: uploaded files', 'ワークベンチ：アップロードしたファイル'],
  '工作台：后台任务': ['Workbench: background tasks', 'ワークベンチ：バックグラウンドタスク']
}

export default dict
