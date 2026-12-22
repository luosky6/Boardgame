/** 后台外框：侧栏菜单、顶栏、登录页（S22） */
import type { Dict } from '@boardgame/i18n'

const dict: Dict = {
  '超出允许范围：不能小于 {{n}}': ['Out of range: must be at least {{n}}', '範囲外です：{{n}}以上にしてください'],
  '超出允许范围：不能大于 {{n}}': ['Out of range: must be at most {{n}}', '範囲外です：{{n}}以下にしてください'],
  桌游店后台: ['Board Game Café Admin', 'ボードゲームカフェ管理画面'],
  首页: ['Home', 'ホーム'],
  退出登录: ['Log out', 'ログアウト'],
  店铺状况: ['Store overview', '店舗状況'],
  运营分析: ['Analytics', '運営分析'],
  现场管理: ['Floor', '現場管理'],
  用户与会员: ['Users & members', 'ユーザーと会員'],
  财务: ['Finance', '財務'],
  审计: ['Audit', '監査'],
  审计日志: ['Audit log', '監査ログ'],
  设备: ['Devices', 'デバイス'],
  系统: ['System', 'システム'],
  '请用小程序（店员模式 → 更多 → 扫一扫）扫描二维码': ['Scan the QR code with the mini program (Staff mode → More → Scan)', 'ミニプログラム（スタッフモード → もっと見る → スキャン）でQRコードを読み取ってください'],
  '已扫码，请在小程序里点"确认登录"': ['Scanned. Tap "Confirm login" in the mini program.', '読み取りました。ミニプログラムで「ログインを確認」をタップしてください'],
  已在小程序里拒绝登录: ['Login was rejected in the mini program', 'ミニプログラムでログインが拒否されました'],
  二维码已过期: ['QR code expired', 'QRコードの有効期限が切れました'],
  '演示店长（demo-manager）': ['Demo manager (demo-manager)', 'デモ店長（demo-manager）'],
  '演示店员（demo-staff）': ['Demo staff (demo-staff)', 'デモスタッフ（demo-staff）'],
  扫码登录: ['QR login', 'QRログイン'],
  账号密码: ['Username & password', 'ID・パスワード'],
  刷新二维码: ['Refresh QR code', 'QRコードを更新'],
  '开发环境：模拟扫码': ['Dev environment: simulate scan', '開発環境：スキャンをシミュレート'],
  模拟扫码并确认: ['Simulate scan and confirm', 'スキャン確認（模擬）']
}

export default dict
