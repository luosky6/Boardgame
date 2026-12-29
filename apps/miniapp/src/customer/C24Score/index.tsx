import { useRouter } from '@tarojs/taro'
import ScoreSheet from '@/components/ScoreSheet'

/** C-24 结算分数（S35）：在桌顾客逐项填写，后端算出总分和名次，可以保存到我的对局。参数 edition_id；从"玩过的桌游"进来时带 visit（那次到店）。 */
export default function C24Score() {
  const { edition_id: editionId = '', visit } = useRouter().params
  return <ScoreSheet editionId={editionId} visit={visit} />
}
