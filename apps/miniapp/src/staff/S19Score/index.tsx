import { useRouter } from '@tarojs/taro'
import ScoreSheet from '@/components/ScoreSheet'
import { useSession } from '@/hooks/useSession'

/** S-19 结算分数（S35）：店员帮玩家算，不能保存成对局。参数 edition_id、table_id。 */
export default function S19Score() {
  useSession({ staff: true })
  const { params } = useRouter()
  return <ScoreSheet staff editionId={params.edition_id ?? ''} tableId={params.table_id} />
}
