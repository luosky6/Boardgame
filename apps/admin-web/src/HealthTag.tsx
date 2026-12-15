import { useQuery } from '@tanstack/react-query'
import { api } from './api'
import { useT } from './i18n'

/** 后端健康状态（S1-AC-01）：顶栏右侧一个小圆点 + 灰字，不用大色块（定稿顶栏只有灰色线性元素） */
export function HealthTag() {
  const { t } = useT()
  const { data, isPending, isError } = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const { data, error } = await api.GET('/health')
      if (error || !data) throw new Error('health')
      return data
    },
    refetchInterval: 30_000
  })
  const [tone, text] = isPending ? ['wait', t('服务检查中')] : isError ? ['bad', t('后端无法连接')] : ['ok', t('服务正常（{{status}}）', { status: data.status })]
  return (
    <span className={`app-health app-health--${tone}`}>
      <i />
      {text}
    </span>
  )
}
