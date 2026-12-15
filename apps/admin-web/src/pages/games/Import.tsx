import { useState } from 'react'
import { Alert, Button, Space, Statistic, Table, Typography } from 'tdesign-react'
import { api, ApiError, getToken, unwrap, type Schemas } from '../../api'
import { useT } from '../../i18n'
import { useWrite } from '../common'
import { importIssueText } from './importIssue'

type Report = Schemas['ImportReport']
type Issue = Schemas['ImportIssue']
const MAX = 2_000_000

/** 批量导入：下载模板 → 选择 CSV → 预览（不写库）→ 确认整批导入；有错误整批不导入 */
export function ImportPanel() {
  const { t } = useT()
  const [file, setFile] = useState<{ name: string; content: string }>()
  const [report, setReport] = useState<Report>()
  const [errors, setErrors] = useState<Issue[]>([])
  const [done, setDone] = useState<Schemas['ImportResult']>()
  const [previewing, setPreviewing] = useState(false)

  const download = async (lang: 'zh' | 'en' | 'ja' = 'zh') => {
    // 模板接口返回 CSV 文本，用带令牌的 fetch 下载；lang 是表头语言，导入时三种表头都能识别
    const res = await fetch(`/api/v1/gam/imports/template?lang=${lang}`, { headers: { Authorization: `Bearer ${getToken()}` } })
    const blob = new Blob([await res.text()], { type: 'text/csv;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = lang === 'zh' ? 'game-import-template.csv' : `game-import-template-${lang}.csv`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  const choose = async (f?: File) => {
    setReport(undefined)
    setErrors([])
    setDone(undefined)
    if (!f) return setFile(undefined)
    if (f.size > MAX) return setErrors([{ line: 0, message: t('文件超过 2 MB，请分成几个文件导入') }])
    setFile({ name: f.name, content: await f.text() })
  }

  const preview = async () => {
    if (!file) return
    setPreviewing(true)
    try {
      const r = await unwrap(api.POST('/api/v1/gam/imports/preview', { body: { file_name: file.name, content: file.content } }))
      setReport(r)
      setErrors(r.errors)
    } catch (e) {
      setErrors([{ line: 0, message: e instanceof Error ? e.message : t('预览失败') }])
    } finally {
      setPreviewing(false)
    }
  }

  const run = useWrite(
    () => unwrap(api.POST('/api/v1/gam/imports', { body: { file_name: file!.name, content: file!.content } })),
    [['gam']],
    t('导入完成')
  )
  const submit = () =>
    run.mutate(undefined, {
      onSuccess: (r) => {
        setDone(r)
        setReport(undefined)
      },
      onError: (e) => {
        if (e instanceof ApiError && Array.isArray(e.details.errors)) setErrors(e.details.errors as Issue[])
      }
    })

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Typography.Text>
        {t(
          'CSV（UTF-8），一行一盒。必填：作品名、版本名、语言。扩展填「所属基础作品」；机制、推荐标签用 | 分隔，必须在词表里；填了库存编号或盒序号的行，再次导入会匹配到已有的盒子，不会重复建。'
        )}
      </Typography.Text>
      <Typography.Text theme='secondary'>
        {t(
          '表头也可以用英文或日文，中、英、日可以混用，导入时按列自动识别。英文例：title、edition、language、min players、max players；日文例：タイトル名、版名、言語、最少人数、最大人数。下载对应语言的模板即可。'
        )}
      </Typography.Text>
      <Space align='center' breakLine>
        <Button variant='outline' onClick={() => download('zh')}>
          {t('下载模板')}
        </Button>
        <Button variant='outline' onClick={() => download('en')}>
          {t('下载英文表头模板')}
        </Button>
        <Button variant='outline' onClick={() => download('ja')}>
          {t('下载日文表头模板')}
        </Button>
        <input type='file' accept='.csv,text/csv' onChange={(e) => choose(e.target.files?.[0])} />
        <Button disabled={!file} loading={previewing} onClick={preview}>
          {t('预览')}
        </Button>
        <Button theme='primary' disabled={!report || report.errors.length > 0} loading={run.isPending} onClick={submit}>
          {t('确认导入')}
        </Button>
      </Space>
      {report && (
        <Space size={48}>
          <Statistic title={t('数据行')} value={report.rows} />
          <Statistic title={t('新作品')} value={report.new_titles} />
          <Statistic title={t('新版本')} value={report.new_editions} />
          <Statistic title={t('新库存')} value={report.new_copies} />
          <Statistic title={t('已存在（跳过）')} value={report.matched_copies} />
        </Space>
      )}
      {done && (
        <Alert
          theme='success'
          message={t('导入完成：新作品 {{titles}}，新版本 {{editions}}，新库存 {{copies}}，已存在 {{matched}}', {
            titles: done.new_titles,
            editions: done.new_editions,
            copies: done.new_copies,
            matched: done.matched_copies
          })}
        />
      )}
      {errors.length > 0 && (
        <>
          <Alert theme='error' message={t('有 {{n}} 处错误，整批不会导入。修改文件后重新选择并预览。', { n: errors.length })} />
          <IssueTable rows={errors} />
        </>
      )}
      {report && report.warnings.length > 0 && (
        <>
          <Alert theme='warning' message={t('提醒（不影响导入）')} />
          <IssueTable rows={report.warnings} />
        </>
      )}
    </Space>
  )
}

function IssueTable({ rows }: { rows: Issue[] }) {
  const { t } = useT()
  return (
    <Table
      rowKey='message'
      size='small'
      data={rows.map((r, i) => ({ ...r, key: i }))}
      columns={[
        { colKey: 'line', title: t('行号'), width: 80, cell: ({ row }: { row: Issue }) => (row.line > 0 ? row.line : '—') },
        { colKey: 'message', title: t('问题'), cell: ({ row }: { row: Issue }) => importIssueText(row) }
      ]}
    />
  )
}
