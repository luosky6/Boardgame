/**
 * 三种模式的选择规则（IA §0，S20）：纯函数，便于测试。
 * - 没有店员身份：一律顾客模式；
 * - 店员：记住上次选的模式，默认店员工作台；
 * - 店长模式只给店长（角色 manager），本机记着店长模式但已不是店长时回到店员模式。
 */
export type Mode = 'customer' | 'staff' | 'manager'

export function pickMode(saved: Mode | undefined, staff?: { role_code: string } | null): Mode {
  if (!staff) return 'customer'
  if (saved === 'manager') return staff.role_code === 'manager' ? 'manager' : 'staff'
  return saved ?? 'staff'
}
