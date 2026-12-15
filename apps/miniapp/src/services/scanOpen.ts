import { t } from '@boardgame/i18n'
import { nav, scan, toast } from '@/adapters'
import { ROUTES } from '@/routes'
import { parseScan } from './scanRouter'

/** 码值 → 打开对应页面。只打开页面，确认操作都在页面里由用户点按（硬性规则 7）。 */
export function openScanned(value: string, isStaff: boolean, source: 'qr' | 'nfc' = 'qr') {
  const target = parseScan(value)
  const q = (text: string) => `?text=${encodeURIComponent(text)}`
  // 碰 NFC（链接带 via=nfc，或适配器报告是 NFC 读到的）：页面埋点记 entry=nfc
  const via = (target.kind === 'table' || target.kind === 'game') && (target.via === 'nfc' || source === 'nfc') ? '&via=nfc' : ''
  switch (target.kind) {
    case 'table':
      nav.to(`${ROUTES.customer.C05Table}?token=${target.token}${via}`)
      return
    case 'pay':
      nav.to(`${ROUTES.customer.C07Pay}?code=${target.code}`)
      return
    case 'game':
      // 盒子标签：店员 → 库存详情，顾客 → 桌游详情（IA §1）
      nav.to(isStaff ? `${ROUTES.staff.S06Copy}?tag=${target.token}${via}` : `${ROUTES.customer.C03Game}?tag=${target.token}${via}`)
      return
    case 'invite':
      nav.to(ROUTES.customer.InviteConfirm + q(target.text))
      return
    case 'adminLogin':
      if (!isStaff) return toast(t('只有门店员工可以登录后台'))
      nav.to(ROUTES.staff.AdminLoginConfirm + q(target.text))
      return
    case 'identity':
      if (!isStaff) return toast(t('这是顾客身份码，请让店员扫描'))
      nav.to(ROUTES.staff.IdentityResult + q(target.text))
      return
    default:
      toast(t('无法识别的码'))
  }
}

export async function scanAndOpen(isStaff: boolean) {
  const res = await scan.scan()
  if (res) openScanned(res.value, isStaff, res.type)
}
