/** 左侧菜单，编号对应 docs/ui/information-architecture.md §3（M-01…M-14） */
export interface MenuItem {
  id: string
  path: string
  title: string
  summary: string
  /** 有其中任一权限点才显示（permissions.md §3）；不填表示所有员工可见 */
  perm?: string[]
  /** 侧栏图标（定稿 FinalAdmin：24 视框、1.8 线宽的线性图标），见 NavIcon */
  icon: string
}

export const MENU: MenuItem[] = [
  { id: 'M-01', path: 'overview', icon: 'home', title: '店铺状况', summary: '实时桌况地图、今日营收和人数、营业日报', perm: ['dat.report.view'] },
  { id: 'M-02', path: 'analytics', icon: 'chart', title: '运营分析', summary: '各类报表', perm: ['dat.report.view'] },
  { id: 'M-03', path: 'floor', icon: 'map', title: '现场管理', summary: '店员端全部功能的网页版' },
  { id: 'M-04', path: 'store', icon: 'gear', title: '门店', summary: '门店信息与营业时间、桌位与桌型、货架、标签、地图编辑器', perm: ['str.layout.manage'] },
  { id: 'M-05', path: 'games', icon: 'dice', title: '桌游', summary: '作品、版本、库存、扩展与兼容关系、标签凭证、批量导入', perm: ['gam.catalog.manage'] },
  { id: 'M-06', path: 'rules', icon: 'list', title: '规则配置', summary: '价格、节假日、促销、优惠券、会员产品、储值档位、商品分类规则', perm: ['plt.config.manage', 'txn.pricing.manage', 'mbr.product.manage'] },
  { id: 'M-07', path: 'members', icon: 'users', title: '用户与会员', summary: '用户、会员卡、储值、欠款、学生资格', perm: ['iam.user.view', 'mbr.product.manage', 'mbr.wallet.adjust'] },
  { id: 'M-08', path: 'finance', icon: 'coin', title: '财务', summary: '订单、支付、退款、对账', perm: ['txn.finance.view'] },
  { id: 'M-09', path: 'staff', icon: 'user', title: '员工', summary: '员工、角色与权限点、工作量', perm: ['iam.staff.manage'] },
  { id: 'M-10', path: 'templates', icon: 'doc', title: '模板', summary: '工单模板、检查清单模板', perm: ['ops.checklist.template'] },
  { id: 'M-11', path: 'data-quality', icon: 'check', title: '数据质量', summary: '数据质量监控', perm: ['dat.report.view'] },
  { id: 'M-12', path: 'audit', icon: 'shield', title: '审计', summary: '审计日志', perm: ['plt.audit.view'] },
  { id: 'M-14', path: 'devices', icon: 'chip', title: '设备', summary: 'RFID 读写器、识别区域、标签推断、影子模式建议', perm: ['iot.view'] },
  { id: 'M-13', path: 'system', icon: 'gear', title: '系统', summary: '系统状态、设置入口、数据导出、备份', perm: ['plt.config.manage', 'dat.export'] }
]
