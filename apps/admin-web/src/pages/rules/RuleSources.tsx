/** M-06 规则资料（S27f）：店长在工作台"找规则"卡片上确认过的来源；这里查看、下载、删除 */
import { dictLabel } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, MessagePlugin, Popconfirm, Space, Table, Typography } from 'tdesign-react'
import { api, errorText, unwrap, type Schemas } from '../../api'
import { useT } from '../../i18n'
import { openRuleFile } from '../agent/run'
import { fmtTime, useWrite } from '../common'

type Source = Schemas['RuleSourceOut']

export function RuleSources() {
  const { t } = useT()
  const { data, isPending } = useQuery({ queryKey: ['rul-sources'], queryFn: () => unwrap(api.GET('/api/v1/rul/sources')) })
  const remove = useWrite(
    (id: string) => unwrap(api.DELETE('/api/v1/rul/sources/{source_id}', { params: { path: { source_id: id } } })),
    [['rul-sources']],
    t('已删除')
  )
  const open = (s: Source) => openRuleFile(s.id, `${s.name}.pdf`).catch((e) => MessagePlugin.error(errorText(e)))
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Alert theme='info' message={t('在门店助手工作台说"帮我找某款桌游的规则书"，核对确认后会出现在这里；建库时上传的规则书也在这里。要用于规则问答，在工作台说"用规则书建库"。')} />
      <Table
        rowKey='id'
        loading={isPending}
        data={data ?? []}
        columns={[
          { colKey: 'title', title: t('桌游'), width: 120 },
          {
            colKey: 'name',
            title: t('名称和出处'),
            cell: ({ row }: { row: Source }) => (
              <Space direction='vertical' size={2}>
                <b>{row.name}</b>
                <span>{`${dictLabel('rul.source_kind', row.kind)} · ${t('{{level}} 级', { level: row.level })}`}</span>
                {row.url ? (
                  <a href={row.url} target='_blank' rel='noopener noreferrer' style={{ overflowWrap: 'anywhere' }}>
                    {row.url}
                  </a>
                ) : (
                  <Typography.Text theme='secondary'>{t('店长上传')}</Typography.Text>
                )}
                <Typography.Text theme='secondary'>{[row.publisher, row.language, row.version].filter(Boolean).join(' · ')}</Typography.Text>
                <Typography.Text theme='secondary'>{t('授权说明：{{text}}', { text: row.license })}</Typography.Text>
                <Typography.Text theme='secondary'>{t('保存于 {{time}}', { time: fmtTime(row.created_at) })}</Typography.Text>
              </Space>
            )
          },
          {
            colKey: 'op',
            title: t('操作'),
            width: 150,
            cell: ({ row }: { row: Source }) => (
              <Space direction='vertical' size={2}>
                {row.size === null ? (
                  <Typography.Text theme='secondary'>{t('只有链接')}</Typography.Text>
                ) : (
                  <Button variant='text' theme='primary' onClick={() => void open(row)}>
                    {t('下载（{{mb}} MB）', { mb: Math.max(0.1, row.size / 1024 / 1024).toFixed(1) })}
                  </Button>
                )}
                <Popconfirm content={t('删除这份资料和保存的文件？')} onConfirm={() => remove.mutate(row.id)}>
                  <Button variant='text' theme='danger'>
                    {t('删除')}
                  </Button>
                </Popconfirm>
              </Space>
            )
          }
        ]}
      />
    </Space>
  )
}
