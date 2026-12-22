/**
 * 找规则卡片（S27f）：一个来源一块，店长打开链接核对，补授权说明，去掉不要的，再确认保存。
 * 各个来源互不影响：有的没保存成功时，成功的已经保存，再试只提交剩下的。
 */
import { dictLabel, dictOptions } from '@boardgame/labels'
import { useState } from 'react'
import { useT } from '../../i18n'
import type { CardData } from './model'
import { initSources, lacksLicense, lacksText, levelOf, toSources, type RuleSourceIn, type SourceDisplay, type SourceForm, type SourceResults, type SourceRow } from './sources'

const drafts = new Map<string, SourceForm>()

export function RuleSourcesCard({
  c,
  editable,
  retry,
  results = {},
  onConfirm,
  onCancel
}: {
  c: CardData
  editable: boolean
  retry: boolean
  results?: SourceResults
  onConfirm: (sources: RuleSourceIn[]) => void
  onCancel: () => void
}) {
  const { t } = useT()
  const d = c.display as unknown as SourceDisplay
  const [form, setForm] = useState<SourceForm>(() => drafts.get(c.card_id) ?? initSources(d))
  const save = (f: SourceForm) => {
    drafts.set(c.card_id, f)
    setForm(f)
  }
  const setRow = (i: number, patch: Partial<SourceRow>) => save({ ...form, rows: form.rows.map((r, j) => (j === i ? { ...r, ...patch } : r)) })
  const body = toSources(d, form, results)
  return (
    <div className='wb-po'>
      <label className='wb-pf wide'>
        <span className='wb-xs wb-muted'>{t('保存到哪款桌游')}</span>
        <select value={form.title} disabled={!editable || retry} onChange={(e) => save({ ...form, title: e.target.value })}>
          <option value=''>{t('请选择')}</option>
          {d.titles.map((x) => (
            <option key={x.id} value={x.id}>
              {x.name}（{x.code}）
            </option>
          ))}
        </select>
      </label>
      {d.sources.map((x, i) => {
        const r = form.rows[i]
        const res = results[x.url]
        const edit = editable && !res?.ok
        const field = (key: 'name' | 'publisher' | 'language' | 'version' | 'license', label: string, max: number, cls = '') => (
          <label className={`wb-pf ${cls}`}>
            <span className='wb-xs wb-muted'>{label}</span>
            <input value={r[key]} maxLength={max} disabled={!edit} onChange={(e) => setRow(i, { [key]: e.target.value })} />
          </label>
        )
        return (
          <div key={x.url} className={`wb-pline${r.keep ? '' : ' off'}${res && !res.ok ? ' bad' : ''}`}>
            <div className='wb-prow'>
              <span className='wb-pname'>{r.name || x.name}</span>
              {r.keep && <span className='wb-tag gray'>{t('{{level}} 级', { level: levelOf(r.kind) })}</span>}
              {res?.ok && <span className='wb-tag ok'>{t('已保存')}</span>}
              {edit && (
                <button className='wb-linkbtn' onClick={() => setRow(i, { keep: !r.keep })}>
                  {r.keep ? t('去掉') : t('恢复')}
                </button>
              )}
            </div>
            {r.keep && (
              <>
                <a className='wb-surl' href={x.url} target='_blank' rel='noopener noreferrer'>
                  <b>{x.site}</b> <span className='wb-xs'>{x.url}</span>
                </a>
                <span className='wb-xs wb-muted'>{t('助手的判断依据：{{text}}', { text: x.basis })}</span>
                {x.saved_for.includes(form.title) && !res && <span className='wb-xs wb-pwarn'>{t('这个网址以前保存过，不会重复保存')}</span>}
                <div className='wb-prow'>
                  <label className='wb-pf'>
                    <span className='wb-xs wb-muted'>{t('种类')}</span>
                    <select value={r.kind} disabled={!edit} onChange={(e) => setRow(i, { kind: e.target.value as SourceRow['kind'] })}>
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
                {edit && lacksLicense(r) && <span className='wb-xs down'>{t('网页上没有找到授权说明，请核对后填写，例如 出版社官网公开提供下载')}</span>}
                {edit && lacksText(r) && <span className='wb-xs down'>{t('名称、发布方和语言不能为空')}</span>}
                <label className='wb-pck'>
                  <input type='checkbox' checked={r.download} disabled={!edit} onChange={(e) => setRow(i, { download: e.target.checked })} />
                  <span className='wb-sm'>{t('下载 PDF 保存到服务器（不勾选就只登记链接）')}</span>
                </label>
              </>
            )}
            {res && !res.ok && <span className='wb-xs down'>{res.error}</span>}
          </div>
        )
      })}
      {editable && (
        <>
          <span className='wb-xs wb-muted'>{t('来源等级是助手判断的，请打开链接核对是不是官方发布。确认后开始下载，可能要一两分钟。')}</span>
          <div className='wb-pft'>
            <span className='wb-sp' />
            {!retry && (
              <button className='wb-btn' onClick={onCancel}>
                {t('取消')}
              </button>
            )}
            <button className='wb-btn pri' disabled={!body} onClick={() => body && onConfirm(body)}>
              {retry ? t('再试一次') : t('确认保存')}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
