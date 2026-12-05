import type { components } from '@boardgame/api-client'
import { Button, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import { ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'

type TablePublic = components['schemas']['TablePublic']

/**
 * C-05 桌位页：扫桌位二维码或碰 NFC 打开（参数 token）。不需要登录，只显示桌位公开信息。
 * S2 只有桌号、桌型、是否停用；"确认入桌"在 S4 加上（硬性规则 7：入桌必须用户确认）。
 */
export default function C05Table() {
  const { params } = useRouter()
  const [table, setTable] = useState<TablePublic>()
  const [error, setError] = useState('')

  useEffect(() => {
    if (!params.token) return setError('链接不完整，请重新扫码')
    call<TablePublic>(`/api/v1/str/tags/${encodeURIComponent(params.token)}`)
      .then(setTable)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 410) setError('标签已失效，请联系店员')
        else if (e instanceof ApiError && e.status === 404) setError('无效的桌位码，请联系店员')
        else setError(errorText(e))
      })
  }, [params.token])

  return (
    <View className='page'>
      {error && (
        <View className='card center'>
          <Text className='error'>{error}</Text>
        </View>
      )}
      {table && (
        <View className='card'>
          <View className='page__title'>
            <Text>
              {table.code}
              {table.name ? ` · ${table.name}` : ''}
            </Text>
          </View>
          <View className='row'>
            <Text>桌型</Text>
            <Text>{table.table_type_name}</Text>
          </View>
          <View className='row'>
            <Text>容量</Text>
            <Text>{table.capacity} 人</Text>
          </View>
          <View className='row'>
            <Text>状态</Text>
            <Text>{table.service_status === 'MAINTENANCE' ? '暂停使用' : '可使用'}</Text>
          </View>
          <View className='muted'>
            <Text>
              {table.service_status === 'MAINTENANCE'
                ? '这张桌暂时停用，请联系店员安排其他桌位。'
                : '请联系店员开台；开台后在这里确认入桌（后续版本开放）。'}
            </Text>
          </View>
        </View>
      )}
      <Button size='mini' onClick={() => nav.reLaunch(ROUTES.entry)}>
        返回首页
      </Button>
    </View>
  )
}
