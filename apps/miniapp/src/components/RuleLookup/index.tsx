import { Input, ScrollView, Text, View } from '@tarojs/components'
import { dictLabel } from '@boardgame/labels'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useT } from '@/i18n'
import { ApiError, errorText } from '@/services/api'
import { rules, type LessonQuery, type LessonUnit, type RuleEntry, type RuleLookupOut } from '@/services/rules'
import Icon from '../Icon'
import { LessonUnitCard } from '../LessonFlow'
import RuleEntryView, { RuleNoteView } from '../RuleEntryView'
import './index.scss'

interface Props {
  editionId: string
  /** 本桌情况；没给的由后端按桌上的登记 */
  at: LessonQuery
  hasLesson: boolean
  /** 拿这个词去问助手 */
  onAsk: (question: string) => void
  /** 已经离桌，或规则资料撤下了 */
  onGone: () => void
  /** 没在查时显示的目录 */
  children?: ReactNode
}

/** 规则速查（S53）：按名称查讲解、说明和规则书条目，不调用模型。看过的内容不影响初次教学的进度 */
export default function RuleLookup({ editionId, at, hasLesson, onAsk, onGone, children }: Props) {
  const { t } = useT()
  const [text, setText] = useState('')
  const [got, setGot] = useState<{ q: string; out: RuleLookupOut }>()
  const [failed, setFailed] = useState('')
  const [open, setOpen] = useState<{ unit: LessonUnit } | { entry: RuleEntry }>()
  const [opening, setOpening] = useState(false)
  const [tries, setTries] = useState(0)
  const live = useRef(true)
  useEffect(
    () => () => {
      live.current = false
    },
    []
  )
  const q = text.trim()
  const fail = (e: unknown) => {
    // 离桌后再试也没用，交给对话页刷新
    if (e instanceof ApiError && e.status === 403) return onGone()
    setFailed(errorText(e))
  }
  const where = JSON.stringify(at)
  // 停一下再查，不是每个字都发请求
  useEffect(() => {
    setFailed('')
    if (!q) return setGot(undefined)
    let off = false
    const timer = setTimeout(() => {
      rules
        .lookup(editionId, { ...at, q })
        .then((out) => !off && setGot({ q, out }))
        .catch((e) => !off && fail(e))
    }, 400)
    return () => {
      off = true
      clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, editionId, where, tries])

  const openUnit = async (u: RuleLookupOut['units'][number]) => {
    if (opening) return
    setOpening(true)
    setFailed('')
    try {
      const unit = await rules.lessonUnit(editionId, u.id, { ...at, role: u.role ?? at.role })
      if (live.current) setOpen({ unit })
    } catch (e) {
      if (live.current) fail(e)
    } finally {
      if (live.current) setOpening(false)
    }
  }

  if (open)
    return (
      <View className='lookup'>
        <View className='lookup__back' onClick={() => setOpen(undefined)}>
          <Icon name='chev' size={32} />
          <Text>{t('返回查询结果')}</Text>
        </View>
        <ScrollView className='lookup__body' scrollY>
          {'unit' in open ? <LessonUnitCard unit={open.unit} live busy={false} onExample={() => undefined} /> : <RuleEntryView entry={open.entry} />}
        </ScrollView>
      </View>
    )

  const out = got?.out
  const none = !!out && !out.units.length && !out.notes.length && !out.entries.length
  return (
    <View className='lookup'>
      <View className='lookup__box'>
        <Icon name='search' size={32} />
        <Input className='lookup__input' value={text} maxlength={40} confirmType='search' placeholder={t('输入卡名、角色名或规则词语')} onInput={(e) => setText(e.detail.value)} />
        {text && (
          <View className='lookup__clear' aria-label={t('清空')} onClick={() => setText('')}>
            <Icon name='close' size={32} />
          </View>
        )}
      </View>
      {!q ? (
        children
      ) : (
        <ScrollView className='lookup__body' scrollY>
          {failed && (
            <Text className='lookup__line' onClick={() => setTries((n) => n + 1)}>
              {t('{{error}}，点这里重试', { error: failed })}
            </Text>
          )}
          {!out && !failed && <Text className='lookup__line'>{t('加载中…')}</Text>}
          {out && (
            <View className={got.q === q ? '' : 'lesson__off'}>
              {none && <Text className='lookup__line'>{t('没有查到“{{q}}”', { q: got.q })}</Text>}
              {out.units.length > 0 && <Text className='toc__kind'>{t('讲解')}</Text>}
              {out.units.map((u) => (
                <View key={u.id} className={`toc__row ${opening ? 'lesson__off' : ''}`} onClick={() => void openUnit(u)}>
                  <View className='list__main'>
                    <Text>{u.title}</Text>
                    <Text className='rules__from'>{[u.role_names.join(t('、')) || dictLabel('rul.lesson_part', u.kind), u.snippet].filter(Boolean).join(' · ')}</Text>
                  </View>
                  <Icon name='chev' size={28} className='lookup__go' />
                </View>
              ))}
              {out.entries.length > 0 && <Text className='toc__kind'>{t('规则书条目')}</Text>}
              {out.entries.map((e, i) => (
                <View key={i} className='toc__row' onClick={() => setOpen({ entry: e })}>
                  <View className='list__main'>
                    <Text className='lookup__title'>{e.title || e.segments.map((s) => s.text).join('')}</Text>
                    <Text className='rules__from'>{e.label}</Text>
                  </View>
                  <Icon name='chev' size={28} className='lookup__go' />
                </View>
              ))}
              {out.notes.length > 0 && <Text className='toc__kind'>{t('说明')}</Text>}
              {out.notes.length > 0 && (
                <View className='lookup__notes'>
                  {out.notes.map((n) => (
                    <RuleNoteView key={n.basis + n.text} note={n} />
                  ))}
                </View>
              )}
              {out.more && <Text className='lookup__line'>{t('还有没列出来的，可以输入更完整的名称')}</Text>}
              {hasLesson && out.need_players && <Text className='lookup__line'>{t('选好人数后，还能查到讲解里的内容')}</Text>}
            </View>
          )}
          {(out || failed) && (
            <View className='btn btn--ghost lookup__ask' onClick={() => onAsk(t('“{{q}}”的规则是什么？', { q }))}>
              {t('问助手“{{q}}”的规则', { q })}
            </View>
          )}
        </ScrollView>
      )}
    </View>
  )
}
