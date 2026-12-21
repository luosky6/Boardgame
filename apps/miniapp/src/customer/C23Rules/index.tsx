import { useRouter } from '@tarojs/taro'
import RulesChat from '@/components/RulesChat'
import type { Topic } from '@/services/basic'

/**
 * C-23 桌游助手：在桌顾客查规则（S24a），默认选本桌的桌游；所有人（不需要登录）做基础查询（S26）。
 * 参数 edition_id：从 C-03 进入时直接选中；topic：从首页气泡进入时直接查这一类；focus=1：光标放进输入框。
 */
export default function C23Rules() {
  const { params } = useRouter()
  return <RulesChat editionId={params.edition_id} topic={params.topic as Topic | undefined} focus={params.focus === '1'} />
}
