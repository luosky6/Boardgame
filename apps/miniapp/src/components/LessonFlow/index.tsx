import { ScrollView, Text, View } from '@tarojs/components'
import { dictLabel } from '@boardgame/labels'
import { useEffect, useState } from 'react'
import { useT } from '@/i18n'
import { errorText } from '@/services/api'
import { contents, demo, kindsOf, offer, queue, skipped as skippedOf, started, type Learning, type LessonPath, type UnitRow } from '@/services/lessonFlow'
import { rules, type LessonUnit } from '@/services/rules'
import Icon from '../Icon'
import type { IconName } from '../Icon/paths'
import LessonText from '../LessonText'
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

/** 初次教学的第一步：确认人数、扩展和角色 */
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
  const out = players != null && !got.counts.includes(players)
  const can = !busy && got.ready && got.players != null && !out
  const counts = got.counts.filter((n) => n > 1 || got.solo)
  const top = Math.max(...got.counts)
  // 预填的人数和扩展在开始时记下来，之后换桌面登记也不会悄悄变
  const begin = (seen: Learning['seen']) => onStart({ ...f, players: players ?? undefined, exts: on, seen, at: undefined, skipped: Object.keys(seen).length ? f.skipped : undefined })
  const chip = (id: string, text: string, active: boolean, go: () => void) => (
    <Text key={id} className={`chip ${active ? 'chip--on' : ''}`} onClick={go}>
      {text}
    </Text>
  )
  return (
    <View className='lesson'>
      <Text className='rules__label'>{t('几个人玩')}</Text>
      <View className='lesson__chips'>{counts.map((n) => chip(`${n}`, got.best_players.includes(n) ? t('{{n}} 人 · 最佳', { n }) : t('{{n}} 人', { n }), n === players, () => setF({ ...f, players: n, exts: on })))}</View>
      {out && <Text className='rules__from'>{t('这样玩支持 {{list}} 人，请选择实际玩的人数', { list: counts.join(t('、')) })}</Text>}
      {got.max_with_exts > top && <Text className='rules__from'>{t('最多 {{n}} 人，超过 {{top}} 人要在下面选上用到的扩展', { n: got.max_with_exts, top })}</Text>}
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
      {!busy && got.players != null && !out && !got.ready && <Text className='rules__infer'>{t('这种人数和扩展的讲解还没有准备好，请店员讲解。')}</Text>}
      {busy && (failed ? retry : <Text className='rules__from'>{t('加载中…')}</Text>)}
      <View className='rules__ops'>
        {can && (
          <View className='btn btn--primary btn--small' onClick={() => begin(started(f) ? f.seen : {})}>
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

/** 每种单元的图标 */
const ICONS: Record<LessonUnit['kind'], IconName> = {
  GOAL: 'star',
  SETUP: 'box',
  TURN: 'refresh',
  ACTION: 'hand',
  END: 'chart',
  PITFALL: 'bell',
  ROLE: 'user',
  DEMO: 'thumb'
}

interface UnitProps {
  unit: LessonUnit
  /** 第几步；从列表或回答里单独打开的没有 */
  n?: number
  total?: number
  updated?: boolean
  /** 这一步前面跳过的单元标题：等店长核对，请店员讲 */
  skipped?: string[]
  /** 最后一条才显示按钮 */
  live: boolean
  busy: boolean
  onExample: () => void
  onCall?: () => void
  /** 已经叫过店员 */
  called?: boolean
  onBack?: () => void
  /** 正在学的就是这个单元，不是从回答里点开的 */
  walked?: boolean
}

/** 一个讲解单元：内容固定，不是模型现写的。"继续""上一步"由对话页固定在输入框上方，正文再长也不用往下找 */
export function LessonUnitCard({ unit, n, total, updated, skipped, live, busy, onExample, onCall, called, onBack, walked }: UnitProps) {
  const { t } = useT()
  const [shown, setShown] = useState(false)
  const [allCites, setAllCites] = useState(false)
  const kind = dictLabel('rul.lesson_part', unit.kind)
  const art = Object.fromEntries((unit.art ?? []).map((x) => [x.name, x.src]))
  return (
    <>
      <View className='lesson__kind'>
        <Icon name={ICONS[unit.kind]} size={32} />
        <Text className='rules__label'>{n ? `${t('第 {{a}} 步，共 {{b}} 步', { a: n, b: total })} · ${kind}` : kind}</Text>
      </View>
      {!!skipped?.length && <Text className='rules__infer'>{t('前面的{{names}}请店员讲', { names: skipped.map((x) => `“${x}”`).join(t('、')) })}</Text>}
      {updated && <Text className='rules__infer'>{t('这一步的内容有更新，请再看一遍')}</Text>}
      <Text className='rules__conclusion' userSelect>
        {unit.title}
      </Text>
      <LessonText text={unit.text} art={art} />
      {shown && unit.example && (
        <View className='rules__details'>
          <View className='rules__detail'>
            <Text className='rules__detail-label'>{t('例子')}</Text>
            <LessonText text={unit.example} art={art} />
          </View>
        </View>
      )}
      {unit.cites.length > 0 && (
        <Text className={`rules__from ${allCites ? '' : 'lesson__cites'}`} onClick={() => setAllCites(!allCites)}>
          {unit.cites.join(t('、'))}
        </Text>
      )}
      {live && (
        <>
          <View className='rules__ops'>
            {onBack && (
              <View className={`btn btn--ghost btn--small ${busy ? 'btn--disabled' : ''}`} onClick={onBack}>
                {unit.kind === 'DEMO' && walked ? t('走完了，开始玩') : t('看其他内容')}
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
        </>
      )}
    </>
  )
}


/** 规则速查里的目录（S35、S53）：列出适合本桌的全部单元，可以只看一类；点哪条打开哪条，看过的打勾，正在看的标出来 */
export function LessonContents({ units, me, open, onOpen }: { units: UnitRow[]; me?: Learning; open?: string; onOpen: (u: UnitRow) => void }) {
  const { t } = useT()
  const kinds = kindsOf(units)
  const [kind, setKind] = useState<UnitRow['kind']>()
  const groups = contents(kind ? units.filter((u) => u.kind === kind) : units)
  const [into, setInto] = useState('')
  // 打开时停在正在看的位置；要等内容排好版
  useEffect(() => {
    const timer = setTimeout(() => setInto(open ? `toc-${open}` : ''), 100)
    return () => clearTimeout(timer)
  }, [open])
  const steps = queue(units)
  return (
    <>
      {kinds.length > 1 && (
        <ScrollView className='toc__kinds' scrollX>
          <Text className={`chip ${kind ? '' : 'chip--on'}`} onClick={() => setKind(undefined)}>
            {t('全部')}
          </Text>
          {kinds.map((k) => (
            <Text key={k} className={`chip ${k === kind ? 'chip--on' : ''}`} onClick={() => setKind(k)}>
              {dictLabel('rul.lesson_part', k)}
            </Text>
          ))}
        </ScrollView>
      )}
      <ScrollView className='toc' scrollY scrollIntoView={into}>
        {groups.flatMap((g) => g.chapters.map((c, i) => (
          <View key={`${g.stage}-${i}`}>
            {groups.length > 1 && i === 0 && <Text className='toc__stage'>{g.stage === 'ROLE' ? t('我的角色') : dictLabel('rul.lesson_stage', g.stage)}</Text>}
            {!kind && <Text className='toc__kind'>{dictLabel('rul.lesson_part', c.kind)}</Text>}
            {c.units.map((u) => {
              const n = steps.indexOf(u) + 1
              const on = u.id === open
              return (
                <View key={u.id} id={`toc-${u.id}`} className={`toc__row ${on ? 'toc__row--on' : ''} ${u.available ? '' : 'lesson__off'}`} onClick={() => u.available && onOpen(u)}>
                  <Text className='toc__n'>{n || ''}</Text>
                  <View className='list__main'>
                    <Text>{u.trigger ?? u.title}</Text>
                    {(u.trigger || !u.available) && <Text className='rules__from'>{u.available ? u.title : t('这部分请店员讲')}</Text>}
                  </View>
                  {on ? <Text className='tag tag--brand'>{t('正在看')}</Text> : me && u.id in me.seen && <Icon name='check' size={36} className='toc__seen' />}
                </View>
              )
            })}
          </View>
        )))}
      </ScrollView>
    </>
  )
}

interface ReadyProps {
  units: UnitRow[]
  hasRoles: boolean
  me: Learning
  live: boolean
  busy: boolean
  onOpen: (u: UnitRow) => void
  /** 不走第一回合，直接开始玩 */
  onSkip: (first: UnitRow) => void
  onSetup: () => void
}

/** 讲完了：先问要不要跟着走一回合，再列出少见情况 */
export function LessonReady({ units, hasRoles, me, live, busy, onOpen, onSkip, onSetup }: ReadyProps) {
  const { t } = useT()
  const first = demo(units, me.role)
  if (first && live && offer(first, me))
    return (
      <>
        <Text className='rules__conclusion'>{t('讲完了，要跟着走一回合吗？')}</Text>
        <Text className='rules__text'>{t('照着说明动手走完第一回合，不会漏掉步骤；也可以直接开始玩。')}</Text>
        <View className='rules__ops'>
          <View className={`btn btn--primary btn--small ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && onOpen(first)}>
            {t('跟着走一回合')}
          </View>
          <View className='btn btn--ghost btn--small' onClick={() => onSkip(first)}>
            {t('直接开始玩')}
          </View>
        </View>
      </>
    )
  const row = (u: UnitRow) => (
    <View key={u.id} className={`rules__link ${live && u.available && !busy ? '' : 'lesson__off'}`} onClick={() => live && !busy && u.available && onOpen(u)}>
      <View className='list__main'>
        <Text>{u.trigger ?? u.title}</Text>
        {(u.trigger || !u.available) && <Text className='rules__from'>{u.available ? u.title : t('这部分请店员讲')}</Text>}
      </View>
    </View>
  )
  // 主要机制里等店长核对的：没讲到，列出来请店员讲
  const off = skippedOf(units).filter((u) => u.stage === 'OPENING')
  const roles = units.filter((u) => u.stage === 'ROLE' && u.id !== first?.id)
  const later = units.filter((u) => u.stage === 'LATER')
  return (
    <>
      <Text className='rules__conclusion'>{t('可以开始玩了')}</Text>
      <Text className='rules__text'>{t('玩的过程中有疑问，随时在下方提问。')}</Text>
      {off.length > 0 && (
        <View className='rules__related'>
          <Text className='rules__label'>{t('还没讲到的')}</Text>
          {off.map(row)}
        </View>
      )}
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
          {first && (
            <View className={`btn btn--ghost btn--small ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && onOpen(first)}>
              {t('跟着走一回合')}
            </View>
          )}
          <View className='btn btn--ghost btn--small' onClick={onSetup}>
            {hasRoles ? t('改人数或角色') : t('改人数')}
          </View>
        </View>
      )}
    </>
  )
}
