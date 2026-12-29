import { useRouter } from '@tarojs/taro'
import RulesChat from '@/components/RulesChat'
import { useSession } from '@/hooks/useSession'

/** S-18 规则速查（S24a）：店员用桌游助手，不要求在桌。参数 table_id：从 S-03 进入时默认选那张桌的桌游；edition_id、part=END：从结算分数页查看怎么算分。 */
export default function S18Rules() {
  useSession({ staff: true })
  const { params } = useRouter()
  return <RulesChat staff tableId={params.table_id} editionId={params.edition_id} players={Number(params.players) || undefined} part={params.part === 'END' ? 'END' : undefined} />
}
