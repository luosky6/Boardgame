import { Text, View } from '@tarojs/components'
import { dictLabel } from '@boardgame/labels'
import { useEffect, useState } from 'react'
import { useT } from '@/i18n'
import { errorText } from '@/services/api'
import { started, type Learning, type LessonPath, type UnitRow } from '@/services/lessonFlow'
import { rules, type LessonUnit } from '@/services/rules'
import './index.scss'

interface SetupProps {
  editionId: string
  tableId?: string
  staff: boolean
  me: Learning
  onStart: (me: Learning) => void
  /** 请店员教学；店员端没有 */
  onCall?: () => void
  called?: boolean
}

/** 初次教学的第一步：确认人数、扩展、角色，选边玩边学或完整教学 */
export function LessonSetup({ editionId, tableId, staff, me, onStart, onCall, called }: SetupProps) {
  const { t } = useT()
  const [f, setF] = useState<Learning>(me)
  const [got, setGot] = useState<LessonPath>()
  const [failed, setFailed] = useState('')
  const key = JSON.stringify([f.players, f.exts, f.role])
  const [gotKey, setGotKey] = useState('') // 目录是按哪种选择取的
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let off = false
    setFailed('')
    rules
      .lessonPath(editionId, { players: f.players, exts: f.exts, role: f.role, table_id: tableId })
      .then((r) => {
        if (off) return
        setGot(r)
        setGotKey(key)
      })
      .catch((e) => !off && setFailed(errorText(e)))
    return () => {
      off = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editionId, tableId, key, tries])
  const retry = (
    <Text className='rules__from' onClick={() => setTries((n) => n + 1)}>
      {failed} · {t('重试')}
    </Text>
  )
  if (!got) return failed ? retry : <Text className='rules__text'>{t('加载中…')}</Text>
  // 选了什么以本机为准；目录还没按新选择取回来时不能开始
  const busy = gotKey !== key
  const players = f.players ?? got.players
  const on = f.exts ?? got.exts.filter((x) => x.on).map((x) => x.key)
  const out = players != null && (players < got.min_players || players > got.max_players)
  const can = !busy && got.ready && got.players != null && !out
  const counts = Array.from({ length: got.max_players - got.min_players + 1 }, (_, i) => got.min_players + i).filter((n) => n > 1 || got.solo)
  // 预填的人数和扩展在开始时记下来，之后换桌面登记也不会悄悄变
  const begin = (seen: Learning['seen']) => onStart({ ...f, players: players ?? undefined, exts: on, seen, at: undefined })
  const chip = (id: string, text: string, active: boolean, go: () => void) => (
    <Text key={id} className={`chip ${active ? 'chip--on' : ''}`} onClick={go}>
      {text}
    </Text>
  )
  return (
    <View className='lesson'>
      <Text className='rules__label'>{t('几个人玩')}</Text>
      <View className='lesson__chips'>{counts.map((n) => chip(`${n}`, t('{{n}} 人', { n }), n === players, () => setF({ ...f, players: n, exts: on })))}</View>
      {out && <Text className='rules__from'>{t('这款桌游支持 {{a}}~{{b}} 人，请选择实际玩的人数', { a: got.min_players, b: got.max_players })}</Text>}
      {got.exts.length > 0 && (
        <>
          <Text className='rules__label'>{t('用到的扩展')}</Text>
          <View className='lesson__chips'>
            {got.exts.map((x) => chip(x.key, x.name, on.includes(x.key), () => setF({ ...f, players: players ?? undefined, exts: on.includes(x.key) ? on.filter((k) => k !== x.key) : [...on, x.key] })))}
          </View>
        </>
      )}
      {got.missing_exts.length > 0 && (
        <Text className='rules__from'>{t('讲解不含{{names}}。可以先学基础规则，或请店员讲解。', { names: got.missing_exts.map((n) => t('《{{name}}》', { name: n })).join(t('、')) })}</Text>
      )}
      {got.roles.length > 0 && (
        <>
          <Text className='rules__label'>{staff ? t('看哪个角色') : t('你的角色')}</Text>
          <View className='lesson__chips'>
            {chip('none', staff ? t('全部角色') : t('还没定'), !f.role, () => setF({ ...f, role: undefined }))}
            {got.roles.map((r) => chip(r.code, r.name, r.code === f.role, () => setF({ ...f, role: r.code })))}
          </View>
          {got.roles
            .filter((r) => r.code === f.role && r.trait)
            .map((r) => (
              <Text key={r.code} className='rules__from'>
                {r.trait}
              </Text>
            ))}
        </>
      )}
      <Text className='rules__label'>{t('怎么学')}</Text>
      {[
        { full: false, name: t('边玩边学'), hint: t('先讲布置和基本玩法就开局，其余玩到时再看') },
        { full: true, name: t('完整教学'), hint: t('开局前把全部内容讲完') }
      ].map((x) => (
        <View key={x.name} className={`lesson__way ${f.full === x.full ? 'lesson__way--on' : ''}`} onClick={() => setF({ ...f, full: x.full })}>
          <Text className='lesson__way-name'>{x.name}</Text>
          <Text className='rules__from'>{x.hint}</Text>
        </View>
      ))}
      {!busy && got.players != null && !out && !got.ready && <Text className='rules__infer'>{t('这种人数和扩展的讲解还没有准备好，请店员讲解。')}</Text>}
      {busy && (failed ? retry : <Text className='rules__from'>{t('加载中…')}</Text>)}
      <View className='rules__ops'>
        {can && (
          <View className='btn btn--primary btn--small' onClick={() => begin(f.seen)}>
            {started(f) ? t('接着学') : t('开始')}
          </View>
        )}
        {started(f) && can && (
          <View className='btn btn--ghost btn--small' onClick={() => begin({})}>
            {t('从头学')}
          </View>
        )}
        {onCall && (
          <View className={`btn btn--ghost btn--small ${called ? 'btn--disabled' : ''}`} onClick={called ? undefined : onCall}>
            {called ? t('已通知店员') : t('请店员教学')}
          </View>
        )}
      </View>
    </View>
  )
}

interface UnitProps {
  unit: LessonUnit
  /** 第几步；从列表或回答里单独打开的没有 */
  n?: number
  total?: number
  updated?: boolean
  /** 最后一条才显示按钮 */
  live: boolean
  busy: boolean
  onNext?: () => void
  onPrev?: () => void
  onExample: () => void
  onCall?: () => void
  /** 已经叫过店员 */
  called?: boolean
  onBack?: () => void
}

/** 一个讲解单元：内容固定，不是模型现写的 */
export function LessonUnitCard({ unit, n, total, updated, live, busy, onNext, onPrev, onExample, onCall, called, onBack }: UnitProps) {
  const { t } = useT()
  const [shown, setShown] = useState(false)
  const kind = dictLabel('rul.lesson_part', unit.kind)
  return (
    <>
      <Text className='rules__label'>{n ? `${t('第 {{a}} 步，共 {{b}} 步', { a: n, b: total })} · ${kind}` : kind}</Text>
      {updated && <Text className='rules__infer'>{t('这一步的内容有更新，请再看一遍')}</Text>}
      <Text className='rules__conclusion' userSelect>
        {unit.title}
      </Text>
      <Text className='rules__text rules__text--lesson' userSelect>
        {unit.text}
      </Text>
      {shown && unit.example && (
        <View className='rules__details'>
          <View className='rules__detail'>
            <Text className='rules__detail-label'>{t('例子')}</Text>
            <Text userSelect>{unit.example}</Text>
          </View>
        </View>
      )}
      {unit.cites.length > 0 && <Text className='rules__from'>{unit.cites.join(t('、'))}</Text>}
      {live && (
        <>
          <View className='rules__ops'>
            {onNext && (
              <View className={`btn btn--primary btn--small ${busy ? 'btn--disabled' : ''}`} onClick={onNext}>
                {n && n === total ? t('讲完了，开始玩') : t('继续')}
              </View>
            )}
            {onPrev && (
              <View className={`btn btn--ghost btn--small ${busy ? 'btn--disabled' : ''}`} onClick={onPrev}>
                {t('上一步')}
              </View>
            )}
            {onBack && (
              <View className={`btn btn--ghost btn--small ${busy ? 'btn--disabled' : ''}`} onClick={onBack}>
                {t('看其他内容')}
              </View>
            )}
            {unit.example && !shown && (
              <View
                className='btn btn--ghost btn--small'
                onClick={() => {
                  setShown(true)
                  onExample()
                }}
              >
                {t('看例子')}
              </View>
            )}
            {onCall && (shown || !unit.example) && (
              <View className={`btn btn--ghost btn--small ${called ? 'btn--disabled' : ''}`} onClick={called ? undefined : onCall}>
                {called ? t('已通知店员') : t('请店员讲这一步')}
              </View>
            )}
          </View>
          <Text className='rules__from'>{t('没看懂可直接在下方提问')}</Text>
        </>
      )}
    </>
  )
}

interface ReadyProps {
  units: UnitRow[]
  hasRoles: boolean
  live: boolean
  busy: boolean
  onOpen: (u: UnitRow) => void
  onSetup: () => void
}

/** 开局前的讲完了：列出玩到时再看的内容 */
export function LessonReady({ units, hasRoles, live, busy, onOpen, onSetup }: ReadyProps) {
  const { t } = useT()
  const row = (u: UnitRow) => (
    <View key={u.id} className={`rules__link ${live && u.available && !busy ? '' : 'lesson__off'}`} onClick={() => live && !busy && u.available && onOpen(u)}>
      <View className='list__main'>
        <Text>{u.trigger ?? u.title}</Text>
        {(u.trigger || !u.available) && <Text className='rules__from'>{u.available ? u.title : t('这部分请店员讲')}</Text>}
      </View>
    </View>
  )
  const roles = units.filter((u) => u.stage === 'ROLE')
  const later = units.filter((u) => u.stage === 'LATER')
  return (
    <>
      <Text className='rules__conclusion'>{t('可以开始玩了')}</Text>
      <Text className='rules__text'>{t('玩的过程中有疑问，随时在下方提问。')}</Text>
      {roles.length > 0 && (
        <View className='rules__related'>
          <Text className='rules__label'>{t('角色')}</Text>
          {roles.map(row)}
        </View>
      )}
      {later.length > 0 && (
        <View className='rules__related'>
          <Text className='rules__label'>{t('遇到这些情况时再看')}</Text>
          {later.map(row)}
        </View>
      )}
      {live && (
        <View className='rules__ops'>
          <View className='btn btn--ghost btn--small' onClick={onSetup}>
            {hasRoles ? t('改人数、角色或讲法') : t('改人数或讲法')}
          </View>
        </View>
      )}
    </>
  )
}
