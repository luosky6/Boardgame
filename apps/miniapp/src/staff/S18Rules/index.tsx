import { useRouter } from '@tarojs/taro'
import RulesChat from '@/components/RulesChat'
import { useSession } from '@/hooks/useSession'

/** S-18 规则速查（S24a）：店员用桌游助手，不要求在桌。参数 table_id：从 S-03 进入时默认选那张桌的桌游。 */
export default function S18Rules() {
  useSession({ staff: true })
  return <RulesChat staff tableId={useRouter().params.table_id} />
}
