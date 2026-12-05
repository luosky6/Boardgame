import type { components } from '@boardgame/api-client'
import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { nav, toast } from '@/adapters'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { ROUTES, STAFF_TABS } from '@/routes'
import { call, errorText } from '@/services/api'
import { scanAndOpen } from '@/services/scanOpen'

type Table = components['schemas']['TableOut']
type TableType = components['schemas']['TableTypeOut']

/**
 * S-01 桌况（S2 部分）：桌位列表与停用 / 恢复（需原因，str.table.maintain）。
 * 地图视图、会话状态、锁桌在 S4 / S10 加入。
 */
export default function S01Tables() {
  const { session, can } = useSession({ staff: true })
  const [tables, setTables] = useState<Table[]>([])
  const [types, setTypes] = useState<Record<string, string>>({})
  const [editing, setEditing] = useState<string>()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const [ts, tt] = await Promise.all([
        call<Table[]>('/api/v1/str/tables'),
        call<TableType[]>('/api/v1/str/table-types')
      ])
      setTables(ts)
      setTypes(Object.fromEntries(tt.map((t) => [t.id, t.name])))
    } catch (e) {
      toast(errorText(e))
    }
  }, [])
  useDidShow(() => {
    load()
  })

  const submit = async (t: Table) => {
    if (!reason.trim()) return toast('请填写原因')
    setBusy(true)
    try {
      const next = t.service_status === 'IN_SERVICE' ? 'MAINTENANCE' : 'IN_SERVICE'
      await call(`/api/v1/str/tables/${t.id}/service`, {
        method: 'POST',
        body: { service_status: next, reason: reason.trim(), version: t.version }
      })
      toast(next === 'MAINTENANCE' ? '已停用' : '已恢复')
      setEditing(undefined)
      setReason('')
      await load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <View className='page'>
      <View className='row'>
        <Text className='page__title'>桌况</Text>
        <Button size='mini' onClick={() => scanAndOpen(true)}>
          扫一扫
        </Button>
      </View>
      {session?.staff && (
        <View className='muted'>
          <Text>
            {session.staff.display_name} · {session.staff.role_name}
          </Text>
        </View>
      )}
      {tables.map((t) => (
        <View key={t.id} className='card'>
          <View className='row'>
            <Text>
              {t.code}
              {t.name ? ` ${t.name}` : ''} · {types[t.table_type_id] ?? ''} · {t.capacity} 人
            </Text>
            <Text className={t.service_status === 'MAINTENANCE' ? 'error' : 'muted'}>
              {t.service_status === 'MAINTENANCE' ? '停用中' : '可用'}
            </Text>
          </View>
          {can('str.table.maintain') && editing !== t.id && (
            <Button size='mini' onClick={() => (setEditing(t.id), setReason(''))}>
              {t.service_status === 'IN_SERVICE' ? '停用' : '恢复'}
            </Button>
          )}
          {editing === t.id && (
            <View>
              <Input
                className='field'
                placeholder={t.service_status === 'IN_SERVICE' ? '停用原因（必填）' : '恢复说明（必填）'}
                maxlength={200}
                value={reason}
                onInput={(e) => setReason(e.detail.value)}
              />
              <View className='row'>
                <Button size='mini' type='primary' loading={busy} disabled={busy} onClick={() => submit(t)}>
                  确认
                </Button>
                <Button size='mini' onClick={() => setEditing(undefined)}>
                  取消
                </Button>
              </View>
            </View>
          )}
        </View>
      ))}
      <Button size='mini' onClick={() => nav.to(ROUTES.staff.S08Messages)}>
        消息中心
      </Button>
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S01Tables} />
    </View>
  )
}
