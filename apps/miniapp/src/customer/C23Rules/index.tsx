import { useRouter } from '@tarojs/taro'
import RulesChat from '@/components/RulesChat'
import type { Topic } from '@/services/basic'

/**
 * C-23 桌游助手：在桌顾客查规则（S24a），默认选本桌的桌游；所有人（不需要登录）做基础查询（S26）。
 * 参数 edition_id：从 C-03 进入时直接选中，带 learn=1 时，新对话先问要不要开始初次教学；part=END 直接打开"结束和算分"那一段（结算分数页进入）；topic：从首页气泡进入时直接查这一类。进入时不弹键盘。
 */
export default function C23Rules() {
  const { params } = useRouter()
  return <RulesChat editionId={params.edition_id} learn={params.learn === '1'} players={Number(params.players) || undefined} part={params.part === 'END' ? 'END' : undefined} topic={params.topic as Topic | undefined} />
}
