/** 左侧菜单，编号对应 docs/ui/information-architecture.md §3（M-01…M-13） */
export interface MenuItem {
  id: string
  path: string
  title: string
  summary: string
}

export const MENU: MenuItem[] = [
  { id: 'M-01', path: 'overview', title: '店铺状况', summary: '实时桌况地图、今日营收和人数、营业日报' },
  { id: 'M-02', path: 'analytics', title: '运营分析', summary: '各类报表' },
  { id: 'M-03', path: 'floor', title: '现场管理', summary: '店员端全部功能的网页版' },
  { id: 'M-04', path: 'store', title: '门店', summary: '门店信息与营业时间、桌位与桌型、货架、标签、地图编辑器' },
  { id: 'M-05', path: 'games', title: '桌游', summary: '作品、版本、库存、扩展与兼容关系、标签凭证、批量导入' },
  { id: 'M-06', path: 'rules', title: '规则配置中心', summary: '价格、节假日、促销、优惠券、会员产品、储值档位、商品分类规则' },
  { id: 'M-07', path: 'members', title: '用户与会员', summary: '用户、会员卡、储值、欠款、学生资格' },
  { id: 'M-08', path: 'finance', title: '财务', summary: '订单、支付、退款、对账' },
  { id: 'M-09', path: 'staff', title: '员工', summary: '员工、角色与权限点、工作量' },
  { id: 'M-10', path: 'templates', title: '模板', summary: '工单模板、检查清单模板' },
  { id: 'M-11', path: 'data-quality', title: '数据质量', summary: '数据质量监控' },
  { id: 'M-12', path: 'audit', title: '审计', summary: '审计日志' },
  { id: 'M-13', path: 'system', title: '系统', summary: '系统设置、备份' }
]
