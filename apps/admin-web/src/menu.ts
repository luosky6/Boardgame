import { N_ } from './i18n'

/** 左侧菜单，编号对应 docs/ui/information-architecture.md §3（M-01…M-14） */
export interface MenuItem {
  id: string
  path: string
  /** 中文原文（N_ 标记），显示时 t(title) */
  title: string
  summary: string
  /** 有其中任一权限点才显示（permissions.md §3）；不填表示所有员工可见 */
  perm?: string[]
  /** 侧栏图标（定稿 FinalAdmin：24 视框、1.8 线宽的线性图标），见 NavIcon */
  icon: string
}

export const MENU: MenuItem[] = [
  { id: 'M-01', path: 'overview', icon: 'home', title: N_('店铺状况'), summary: N_('实时桌况地图、今日营收和人数、营业日报'), perm: ['dat.report.view'] },
  { id: 'M-02', path: 'analytics', icon: 'chart', title: N_('运营分析'), summary: N_('各类报表'), perm: ['dat.report.view'] },
  { id: 'M-03', path: 'floor', icon: 'map', title: N_('现场管理'), summary: N_('店员端全部功能的网页版') },
  { id: 'M-04', path: 'store', icon: 'gear', title: N_('门店'), summary: N_('门店信息与营业时间、桌位与桌型、货架、标签、地图编辑器'), perm: ['str.layout.manage'] },
  { id: 'M-05', path: 'games', icon: 'dice', title: N_('桌游'), summary: N_('作品、版本、库存、扩展与兼容关系、标签凭证、批量导入'), perm: ['gam.catalog.manage'] },
  { id: 'M-06', path: 'rules', icon: 'list', title: N_('规则配置'), summary: N_('价格、节假日、促销、优惠券、会员产品、储值档位、商品分类规则'), perm: ['plt.config.manage', 'txn.pricing.manage', 'mbr.product.manage'] },
  { id: 'M-07', path: 'members', icon: 'users', title: N_('用户与会员'), summary: N_('用户、会员卡、储值、欠款、学生资格'), perm: ['iam.user.view', 'mbr.product.manage', 'mbr.wallet.adjust'] },
  { id: 'M-08', path: 'finance', icon: 'coin', title: N_('财务'), summary: N_('订单、支付、退款、对账'), perm: ['txn.finance.view'] },
  { id: 'M-09', path: 'staff', icon: 'user', title: N_('员工'), summary: N_('员工、角色与权限点、工作量'), perm: ['iam.staff.manage'] },
  { id: 'M-10', path: 'templates', icon: 'doc', title: N_('模板'), summary: N_('工单模板、检查清单模板'), perm: ['ops.checklist.template'] },
  { id: 'M-11', path: 'data-quality', icon: 'check', title: N_('数据质量'), summary: N_('数据质量监控'), perm: ['dat.report.view'] },
  { id: 'M-12', path: 'audit', icon: 'shield', title: N_('审计'), summary: N_('审计日志'), perm: ['plt.audit.view'] },
  { id: 'M-14', path: 'devices', icon: 'chip', title: N_('设备'), summary: N_('RFID 读写器、识别区域、标签推断、影子模式建议'), perm: ['iot.view'] },
  { id: 'M-13', path: 'system', icon: 'gear', title: N_('系统'), summary: N_('系统状态、设置入口、数据导出、备份'), perm: ['plt.config.manage', 'dat.export'] }
]
