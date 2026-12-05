import { Button, Input, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useState } from 'react'
import { nav, toast } from '@/adapters'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { ApiError, call, errorText } from '@/services/api'
import { COPY_STATUS, STAFF_TRANSITIONS, type CopyDetail, type CopyPublic, type CopyStatus } from '@/services/games'

const TAG_KIND = { NFC: 'NFC', QR: '二维码', UHF: 'UHF' } as const
const fmt = (iso: string) => new Date(iso).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })

/**
 * S-06 库存详情：编号、作品版本、状态、归属货架层、标签、位置历史；送检、送修、上架（可填备注）。
 * 参数 id，或 tag（扫盒子码 / 从 C-03 转来）。退役、改归属层、发标签在后台 M-05 做。
 */
export default function S06Copy() {
  const { params } = useRouter()
  const { can } = useSession({ staff: true })
  const [copy, setCopy] = useState<CopyDetail>()
  const [error, setError] = useState('')
  const [target, setTarget] = useState<CopyStatus>()
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      let id = params.id
      if (!id && params.tag) id = (await call<CopyPublic>(`/api/v1/gam/tags/${encodeURIComponent(params.tag)}`)).id
      if (!id) return setError('链接不完整')
      setCopy(await call<CopyDetail>(`/api/v1/gam/copies/${id}`))
    } catch (e) {
      if (e instanceof ApiError && e.status === 410) setError('这个标签已失效，请到后台重新发放')
      else setError(errorText(e))
    }
  }, [params.id, params.tag])
  useEffect(() => {
    load()
  }, [load])

  const submit = async () => {
    if (!copy || !target) return
    setBusy(true)
    try {
      const out = await call<CopyDetail>(`/api/v1/gam/copies/${copy.id}/status`, {
        method: 'POST',
        body: { status: target, reason: note.trim() || null, version: copy.version }
      })
      setCopy(out)
      setTarget(undefined)
      setNote('')
      toast(`已改为${COPY_STATUS[out.status]}`)
    } catch (e) {
      toast(errorText(e))
      if (e instanceof ApiError && e.status === 409) load()
    } finally {
      setBusy(false)
    }
  }

  return (
    <View className='page'>
      {error && (
        <View className='card center'>
          <Text className='error'>{error}</Text>
        </View>
      )}
      {copy && (
        <View>
          <View className='card'>
            <View className='page__title'>
              <Text>{copy.title_name}</Text>
            </View>
            <View className='row'>
              <Text>编号</Text>
              <Text>{copy.code}</Text>
            </View>
            <View className='row'>
              <Text>版本</Text>
              <Text>
                {copy.edition_name}（{copy.language}）
              </Text>
            </View>
            <View className='row'>
              <Text>状态</Text>
              <Text className={copy.status === 'ON_SHELF' ? '' : 'error'}>{COPY_STATUS[copy.status]}</Text>
            </View>
            <View className='row'>
              <Text>归属货架层</Text>
              <Text>{copy.home_shelf_code ?? '未设置'}</Text>
            </View>
            {copy.note && (
              <View className='muted'>
                <Text>备注：{copy.note}</Text>
              </View>
            )}
          </View>

          {can('gam.copy.status') && STAFF_TRANSITIONS[copy.status].length > 0 && (
            <View className='card'>
              <View className='row'>
                {STAFF_TRANSITIONS[copy.status].map((t) => (
                  <Button key={t.to} size='mini' type={target === t.to ? 'primary' : 'default'} onClick={() => setTarget(target === t.to ? undefined : t.to)}>
                    {t.label}
                  </Button>
                ))}
              </View>
              {target && (
                <View>
                  <Input className='field' placeholder='备注（选填，例如缺了哪些配件）' maxlength={200} value={note} onInput={(e) => setNote(e.detail.value)} />
                  <Button size='mini' type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
                    确认改为{COPY_STATUS[target]}
                  </Button>
                </View>
              )}
            </View>
          )}

          <View className='card'>
            <View className='card__title'>
              <Text>标签</Text>
            </View>
            {copy.tags.length === 0 && <Text className='muted'>还没有发放标签</Text>}
            {copy.tags.map((t) => (
              <View key={t.id} className='row'>
                <Text>
                  {TAG_KIND[t.kind]}
                  {t.epc ? ` ${t.epc}` : ''}
                </Text>
                <Text className='muted'>{t.status === 'ACTIVE' ? `有效 · ${fmt(t.bound_at)}` : `已撤销 · ${fmt(t.revoked_at ?? t.bound_at)}`}</Text>
              </View>
            ))}
          </View>

          <View className='card'>
            <View className='card__title'>
              <Text>位置历史</Text>
            </View>
            {copy.locations.length === 0 && <Text className='muted'>暂无</Text>}
            {copy.locations.map((l) => (
              <View key={`${l.location_id}-${l.from_at}`} className='row'>
                <Text>{l.location_code ?? l.location_type}</Text>
                <Text className='muted'>
                  {fmt(l.from_at)} 起{l.to_at ? ` 至 ${fmt(l.to_at)}` : '（当前）'}
                </Text>
              </View>
            ))}
          </View>
        </View>
      )}
      <Button size='mini' onClick={() => nav.backOr(ROUTES.staff.S05Games)}>
        返回
      </Button>
    </View>
  )
}
