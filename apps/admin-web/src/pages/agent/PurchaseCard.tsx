/**
 * 采购入库卡片（S27e）：一行一款，店长核对、修改、去掉，点一次确认整单入库。
 * 改过的内容按卡片编号记在内存里：开关右侧面板时组件会重建，不能丢。
 */
import { dictLabel, dictOptions } from '@boardgame/labels'
import { useState } from 'react'
import { N_, useT } from '../../i18n'
import { fenYuan, type CardData } from './model'
import { initForm, problemsOf, toOrder, totals, type Display, type Form, type Problem, type PurchaseOrder, type Row } from './purchase'

const drafts = new Map<string, Form>()

const NOTE: Record<string, string> = {
  SAME_DAY: N_('库里已有同一天采购的，可能已经录过'),
  GSTONE_FAILED: N_('集石资料没读到，请手工填写'),
  BAD_PRICE: N_('单价认不出，请核对')
}
const PROBLEM: Record<Problem, string> = {
  PICK: N_('请选择归到哪里'),
  COUNT: N_('数量要在 1~50 之间'),
  PRICE: N_('单价格式不对'),
  TITLE: N_('请填写名称、人数、时长（分钟）和难度（1~5）'),
  EDITION: N_('请填写版本名称和语言')
}

export function PurchaseCard({
  c,
  editable,
  retry,
  done,
  errorLine,
  onConfirm,
  onCancel
}: {
  c: CardData
  editable: boolean
  retry: boolean
  done: boolean
  errorLine?: number
  onConfirm: (order: PurchaseOrder) => void
  onCancel: () => void
}) {
  const { t } = useT()
  const d = c.display as unknown as Display
  const [form, setForm] = useState<Form>(() => drafts.get(c.card_id) ?? initForm(d))
  const save = (f: Form) => {
    drafts.set(c.card_id, f)
    setForm(f)
  }
  const setRow = (i: number, patch: Partial<Row>) => save({ ...form, rows: form.rows.map((r, j) => (j === i ? { ...r, ...patch } : r)) })
  const sum = totals(form)
  const order = toOrder(d, form)
  const todo = d.lines.filter((x, i) => problemsOf(x, form.rows[i]).length).length
  const field = (i: number, key: keyof Row, label: string, cls = '') => (
    <label className={`wb-pf ${cls}`}>
      <span className='wb-xs wb-muted'>{label}</span>
      <input value={String(form.rows[i][key])} disabled={!editable} onChange={(e) => setRow(i, { [key]: e.target.value })} />
    </label>
  )
  let no = 0 // 去掉的行不编号，和后端报错里的"第几行"一致
  return (
    <div className='wb-po'>
      <div className='wb-prow'>
        <label className='wb-pf'>
          <span className='wb-xs wb-muted'>{t('采购日期')}</span>
          <input type='date' value={form.day} disabled={!editable} onChange={(e) => save({ ...form, day: e.target.value })} />
        </label>
        <label className='wb-pf'>
          <span className='wb-xs wb-muted'>{t('采购渠道')}</span>
          <select value={form.channel} disabled={!editable} onChange={(e) => save({ ...form, channel: e.target.value })}>
            <option value=''>{t('未知')}</option>
            {dictOptions('gam.purchase_channel', form.channel || null).map((o) => (
              <option key={o.value} value={o.value}>
                {dictLabel('gam.purchase_channel', o.value)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {d.lines.map((x, i) => {
        const r = form.rows[i]
        if (!r.keep)
          return (
            <div key={i} className='wb-pline off'>
              <div className='wb-prow'>
                <span className='wb-pname'>{x.name}</span>
                {editable && (
                  <button className='wb-linkbtn' onClick={() => setRow(i, { keep: true })}>
                    {t('恢复这一行')}
                  </button>
                )}
              </div>
            </div>
          )
        no += 1
        const kind = r.pick === null ? undefined : x.choices[r.pick]?.kind
        const problems = editable ? problemsOf(x, r) : []
        return (
          <div key={i} className={`wb-pline${errorLine === no ? ' bad' : ''}`}>
            <div className='wb-prow'>
              <span className='wb-pname'>
                {no}. {x.name}
              </span>
              {field(i, 'count', t('数量'), 'num')}
              {field(i, 'price', t('单价（元）'), 'num')}
              {editable && (
                <button className='wb-linkbtn' onClick={() => setRow(i, { keep: false })}>
                  {t('去掉')}
                </button>
              )}
            </div>
            <label className='wb-pf wide'>
              <span className='wb-xs wb-muted'>{t('归到')}</span>
              <select
                value={r.pick === null ? '' : String(r.pick)}
                disabled={!editable}
                onChange={(e) => setRow(i, { pick: e.target.value === '' ? null : Number(e.target.value) })}
              >
                <option value=''>{t('请选择')}</option>
                {x.choices.map((o, j) => (
                  <option key={j} value={String(j)}>
                    {o.kind === 'EDITION'
                      ? t('已有：{{title}} {{edition}}（{{language}}），现有 {{n}} 盒', {
                          title: o.title ?? '',
                          edition: o.edition ?? '',
                          language: o.language ?? '',
                          n: o.copies ?? 0
                        })
                      : o.kind === 'NEW_EDITION'
                        ? t('在"{{title}}"下新建版本', { title: o.title ?? '' })
                        : t('新建作品')}
                  </option>
                ))}
              </select>
            </label>
            {kind === 'NEW_TITLE' && (
              <div className='wb-prow'>
                {field(i, 'title', t('作品名称'), 'grow')}
                {field(i, 'min', t('最少人数'), 'num')}
                {field(i, 'max', t('最多人数'), 'num')}
                {field(i, 'minutes', t('时长（分钟）'), 'num')}
                {field(i, 'difficulty', t('难度（1~5）'), 'num')}
                {field(i, 'base', t('所属基础作品（扩展才填）'), 'grow')}
              </div>
            )}
            {kind && kind !== 'EDITION' && (
              <div className='wb-prow'>
                {field(i, 'edition', t('版本名称'), 'grow')}
                {field(i, 'language', t('语言'))}
                {field(i, 'publisher', t('出版社（可不填）'), 'grow')}
              </div>
            )}
            {editable && x.notes.map((n) => (
              <span key={n} className='wb-xs wb-pwarn'>
                {t(NOTE[n] ?? n)}
              </span>
            ))}
            {problems.map((p) => (
              <span key={p} className='wb-xs down'>
                {t(PROBLEM[p])}
              </span>
            ))}
          </div>
        )
      })}
      <div className='wb-sm'>
        <b>{t('共 {{n}} 盒，合计 {{sum}}', { n: sum.boxes, sum: fenYuan(sum.fen) })}</b>
        {sum.unpriced > 0 && <span className='wb-muted'> · {t('{{n}} 行没有单价，按未知保存', { n: sum.unpriced })}</span>}
      </div>
      {done && !drafts.has(c.card_id) && (
        <span className='wb-xs wb-muted'>{t('这里是助手最初整理的内容；确认前改过的，以桌游页面里的库存为准。')}</span>
      )}
      {editable && d.stated_total_fen !== null && d.stated_total_fen !== sum.fen && (
        <span className='wb-xs wb-pwarn'>{t('采购单上写的合计是 {{sum}}，可能有运费或优惠，请核对', { sum: fenYuan(d.stated_total_fen) })}</span>
      )}
      {editable && sum.boxes > 200 && <span className='wb-xs down'>{t('一单最多 200 盒')}</span>}
      {editable && (
        <>
          <span className='wb-xs wb-muted'>{t('确认后整单一起入库；任何一行失败，整单都不入库。')}</span>
          <div className='wb-pft'>
            {todo > 0 && <span className='wb-xs down'>{t('还有 {{n}} 行没填完', { n: todo })}</span>}
            <span className='wb-sp' />
            {!retry && (
              <button className='wb-btn' onClick={onCancel}>
                {t('取消')}
              </button>
            )}
            <button className='wb-btn pri' disabled={!order} onClick={() => order && onConfirm(order)}>
              {retry ? t('再试一次') : t('确认入库')}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
