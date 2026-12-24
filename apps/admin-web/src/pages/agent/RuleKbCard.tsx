/**
 * 规则书建库卡片（S24c）：选桌游版本和要用的规则书，上传的 PDF 补上说明，核对外发和授权后开始后台建库。
 */
import { dictLabel, dictOptions } from '@boardgame/labels'
import { useState } from 'react'
import { N_, useT } from '../../i18n'
import type { CardData } from './model'
import { chooseTitle, extOptions, hasBook, initKb, lacksExt, lacksInfo, needsCopyOk, OTHER_EXT, scannedPages, shown, toBuild, type KbDisplay, type KbForm, type KbRow, type RuleBuildIn } from './rulekb'

const drafts = new Map<string, KbForm>()

const PROBLEM: Record<string, string> = {
  NO_FILE: N_('只登记了链接，没有文件，不能建库'),
  PASSWORD: N_('这份 PDF 有打开密码，不能建库'),
  BROKEN: N_('这份 PDF 打不开'),
  TOO_LONG: N_('页数太多，不能建库')
}

export function RuleKbCard({
  c,
  editable,
  retry,
  onConfirm,
  onCancel
}: {
  c: CardData
  editable: boolean
  retry: boolean
  onConfirm: (build: RuleBuildIn) => void
  onCancel: () => void
}) {
  const { t } = useT()
  const d = c.display as unknown as KbDisplay
  const [form, setForm] = useState<KbForm>(() => drafts.get(c.card_id) ?? initKb(d))
  const save = (f: KbForm) => {
    drafts.set(c.card_id, f)
    setForm(f)
  }
  const setRow = (i: number, patch: Partial<KbRow>) => save({ ...form, rows: form.rows.map((r, j) => (j === i ? { ...r, ...patch } : r)) })
  const body = toBuild(d, form)
  const editions = d.titles.find((x) => x.id === form.title)?.editions ?? []
  const scanned = scannedPages(d, form)
  return (
    <div className='wb-po'>
      <div className='wb-prow'>
        <label className='wb-pf grow'>
          <span className='wb-xs wb-muted'>{t('桌游')}</span>
          <select value={form.title} disabled={!editable} onChange={(e) => save(chooseTitle(d, form, e.target.value))}>
            <option value=''>{t('请选择')}</option>
            {d.titles.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}（{x.code}）
              </option>
            ))}
          </select>
        </label>
        <label className='wb-pf grow'>
          <span className='wb-xs wb-muted'>{t('版本')}</span>
          <select value={form.edition} disabled={!editable} onChange={(e) => save({ ...form, edition: e.target.value })}>
            <option value=''>{t('请选择')}</option>
            {editions.map((x) => (
              <option key={x.id} value={x.id}>
                {[x.name, x.language].filter(Boolean).join(' · ')}
              </option>
            ))}
          </select>
        </label>
      </div>
      {form.title && editions.length === 0 && <span className='wb-xs down'>{t('这款桌游还没有版本，请先在桌游库里加一个版本')}</span>}
      {d.docs.map((x, i) => {
        if (!shown(d, x, form)) return null
        const r = form.rows[i]
        const ext = extOptions(d, form.title, x)
        const field = (key: 'name' | 'publisher' | 'language' | 'version' | 'license', label: string, max: number, cls = '') => (
          <label className={`wb-pf ${cls}`}>
            <span className='wb-xs wb-muted'>{label}</span>
            <input value={r[key]} maxLength={max} disabled={!editable} onChange={(e) => setRow(i, { [key]: e.target.value })} />
          </label>
        )
        return (
          <div key={x.source_id ?? x.file_id} className={`wb-pline${r.keep ? '' : ' off'}`}>
            <div className='wb-prow'>
              <span className='wb-pname'>{r.name || x.name}</span>
              <span className='wb-tag gray'>{x.file_id ? t('上传的文件') : dictLabel('rul.source_kind', x.kind)}</span>
              {editable && x.problem === null && (
                <button className='wb-linkbtn' onClick={() => setRow(i, { keep: !r.keep })}>
                  {r.keep ? t('去掉') : t('恢复')}
                </button>
              )}
            </div>
            {x.problem !== null && <span className='wb-xs down'>{t(PROBLEM[x.problem] ?? x.problem)}</span>}
            {x.problem === null && r.keep && (
              <>
                <span className='wb-xs wb-muted'>
                  {t('共 {{n}} 页', { n: x.pages ?? 0 })}
                  {x.scanned ? ` · ${t('{{n}} 页没有文字，要做文字识别', { n: x.scanned })}` : ''}
                </span>
                {x.copy_limited && <span className='wb-xs wb-pwarn'>{t('这份 PDF 标明不允许复制文字')}</span>}
                {form.title && (
                  <div className='wb-prow'>
                    <label className='wb-pf grow'>
                      <span className='wb-xs wb-muted'>{t('属于')}</span>
                      <select value={r.ext} disabled={!editable} onChange={(e) => setRow(i, { ext: e.target.value })}>
                        {ext.base && <option value=''>{t('基础版')}</option>}
                        {ext.list.map((e) => (
                          <option key={e.id} value={e.id}>
                            {t('扩展：{{name}}', { name: [e.name, e.edition].filter(Boolean).join(' · ') })}
                          </option>
                        ))}
                        {ext.base && <option value={OTHER_EXT}>{t('店里没有登记的扩展')}</option>}
                      </select>
                    </label>
                    {r.ext === OTHER_EXT && (
                      <label className='wb-pf grow'>
                        <span className='wb-xs wb-muted'>{t('扩展名称')}</span>
                        <input value={r.extName} maxLength={64} disabled={!editable} onChange={(e) => setRow(i, { extName: e.target.value })} />
                      </label>
                    )}
                  </div>
                )}
                {editable && lacksExt(r) && <span className='wb-xs down'>{t('请填写扩展名称')}</span>}
                {x.file_id && (
                  <>
                    <div className='wb-prow'>
                      <label className='wb-pf'>
                        <span className='wb-xs wb-muted'>{t('种类')}</span>
                        <select value={r.kind} disabled={!editable} onChange={(e) => setRow(i, { kind: e.target.value as KbRow['kind'] })}>
                          {dictOptions('rul.source_kind', r.kind).map((o) => (
                            <option key={o.value} value={o.value}>
                              {dictLabel('rul.source_kind', o.value)}
                            </option>
                          ))}
                        </select>
                      </label>
                      {field('name', t('名称'), 120, 'grow')}
                    </div>
                    <div className='wb-prow'>
                      {field('publisher', t('发布方'), 64, 'grow')}
                      {field('language', t('语言'), 32)}
                      {field('version', t('版本（可不填）'), 64)}
                    </div>
                    {field('license', t('授权说明'), 300, 'wide')}
                    {editable && lacksInfo(x, r) && <span className='wb-xs down'>{t('请填写名称、发布方、语言和授权说明，例如 出版社官网公开提供下载')}</span>}
                  </>
                )}
              </>
            )}
          </div>
        )
      })}
      {editable && (
        <>
          {!hasBook(d, form) && <span className='wb-xs down'>{t('至少要有一份基础版的规则书')}</span>}
          <span className='wb-xs wb-muted'>
            {t('确认后，规则书的文字会发给 DeepSeek 整理和出题。')}
            {scanned > 0 && t('没有文字的 {{n}} 页会把页面图片发给 DeepSeek 识别。', { n: scanned })}
            {t('最多花 {{yuan}} 元，到了就停。结果是草稿，核对并发布后才会用来回答问题。', { yuan: (d.max_micro / 1_000_000).toFixed(2) })}
          </span>
          {d.pictures && (
            <span className='wb-xs wb-pwarn'>
              {t('有文字的页里，占整页 {{a}}%~{{b}}% 的图片会列出来让您核对。更小的表格、画在整页底图里的表格不会提示，请自己翻看规则书。', { a: d.pictures[0], b: d.pictures[1] })}
            </span>
          )}
          {needsCopyOk(d, form) && (
            <label className='wb-pck'>
              <input type='checkbox' checked={form.copyOk} onChange={(e) => save({ ...form, copyOk: e.target.checked })} />
              <span className='wb-sm'>{t('我确认本店已取得授权，可以提取限制复制的规则书文字并交给 AI 使用')}</span>
            </label>
          )}
          <div className='wb-pft'>
            <span className='wb-sp' />
            {!retry && (
              <button className='wb-btn' onClick={onCancel}>
                {t('取消')}
              </button>
            )}
            <button className='wb-btn pri' disabled={!body} onClick={() => body && onConfirm(body)}>
              {retry ? t('再试一次') : t('开始建库')}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
