import { DictPill } from '../../dicts'
import { dictLabel, dictOptions } from '@boardgame/labels'
import { useInfiniteQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Dialog, Drawer, Input, InputNumber, Popconfirm, Select, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { Detail, DetailHead, Empty, InfoGrid, Pill, Section } from '../../components/Detail'
import { N_, useT } from '../../i18n'
import { Qr, qrDataUrl } from '../../components/Qr'
import { fmtTime, useWrite } from '../common'
import { TRANSITIONS, useAllTitles, useLayers, useTitle, type Copy, type CopyDetail, type CopyStatus, type ManualStatus } from './shared'
import { MaintenanceSection, ManifestSection, PlacementHistory } from './Upkeep'
import { PurchaseDialog, PurchaseSection } from './Purchase'
import { useSession } from '../../session'
import { useQuery } from '@tanstack/react-query'

const PAGE = 200
type TagIssued = Schemas['AssetTagIssued']

/** 库存：筛选、入库、详情抽屉（归属层、状态、退役、标签发放 / 撤销、位置历史；S6 配件清单、维修记录、在桌记录） */
export function Copies() {
  const { t } = useT()
  const [q, setQ] = useState('')
  const [status, setStatus] = useState<CopyStatus | ''>('')
  const [shelf, setShelf] = useState<string>('')
  const [applied, setApplied] = useState({ q: '', status: '' as CopyStatus | '', shelf: '' })
  const [adding, setAdding] = useState(false)
  const [openId, setOpenId] = useState<string>()
  const [picked, setPicked] = useState<string[]>([])
  const [buying, setBuying] = useState(false)
  const { data: layers = [] } = useLayers()
  const { can } = useSession()
  const pricing = can('gam.catalog.manage')

  const list = useInfiniteQuery({
    queryKey: ['gam', 'copies', applied],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/v1/gam/copies', {
          params: {
            query: {
              q: applied.q || undefined,
              status: applied.status || undefined,
              shelf_zone_id: applied.shelf || undefined,
              after_code: pageParam,
              limit: PAGE
            }
          }
        })
      ),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1].code : undefined)
  })
  const rows = list.data?.pages.flat() ?? []

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space>
        <Input placeholder={t('编号或作品名')} value={q} onChange={(v) => setQ(String(v))} clearable style={{ width: 220 }} />
        <Select
          placeholder={t('状态（默认不含退役）')}
          clearable
          style={{ width: 200 }}
          value={status}
          options={dictOptions('gam.copy_status')}
          onChange={(v) => setStatus((v as CopyStatus) ?? '')}
        />
        <Select
          placeholder={t('归属货架层')}
          clearable
          filterable
          style={{ width: 160 }}
          value={shelf}
          options={layers.map((l) => ({ label: l.code, value: l.id }))}
          onChange={(v) => setShelf((v as string) ?? '')}
        />
        <Button onClick={() => setApplied({ q: q.trim(), status, shelf })}>{t('查询')}</Button>
        <Button theme='primary' onClick={() => setAdding(true)}>
          {t('入库')}
        </Button>
        {pricing && (
          <Button variant='outline' disabled={!picked.length} onClick={() => setBuying(true)}>
            {picked.length ? t('设置采购信息（{{n}}）', { n: picked.length }) : t('设置采购信息')}
          </Button>
        )}
      </Space>
      <Table
        rowKey='id'
        loading={list.isLoading}
        data={rows}
        selectedRowKeys={picked}
        onSelectChange={(keys) => setPicked(keys.map(String))}
        columns={[
          ...(pricing ? [{ colKey: 'row-select', type: 'multiple' as const, width: 46 }] : []),
          { colKey: 'code', title: t('编号'), width: 200 },
          { colKey: 'title_name', title: t('作品') },
          { colKey: 'edition_name', title: t('版本'), cell: ({ row }: { row: Copy }) => `${row.edition_name}（${row.language}）` },
          { colKey: 'status', title: t('状态'), width: 110, cell: ({ row }: { row: Copy }) => <DictPill type='gam.copy_status' value={row.status} /> },
          { colKey: 'home_shelf_code', title: t('归属层'), width: 110 },
          { colKey: 'note', title: t('备注'), ellipsis: true },
          {
            colKey: 'op',
            title: t('操作'),
            width: 90,
            cell: ({ row }: { row: Copy }) => (
              <Button variant='text' onClick={() => setOpenId(row.id)}>
                {t('详情')}
              </Button>
            )
          }
        ]}
      />
      {list.hasNextPage && (
        <Button variant='outline' loading={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
          {t('加载更多')}
        </Button>
      )}
      {adding && <AddCopies onClose={() => setAdding(false)} />}
      {buying && (
        <PurchaseDialog
          copyIds={picked}
          onClose={() => {
            setBuying(false)
            setPicked([])
          }}
        />
      )}
      <Drawer className='detail-drawer' visible={!!openId} size='640px' header={t('库存详情')} footer={false} onClose={() => setOpenId(undefined)}>
        {openId && <CopyPanel id={openId} />}
      </Drawer>
    </Space>
  )
}

function AddCopies({ onClose }: { onClose: () => void }) {
  const { t } = useT()
  const { data: titles = [] } = useAllTitles()
  const { data: layers = [] } = useLayers()
  const [titleId, setTitleId] = useState<string>()
  const { data: title } = useTitle(titleId)
  const [f, setF] = useState<{ edition_id?: string; count: number; code: string; shelf?: string; note: string }>({ count: 1, code: '', note: '' })
  const [created, setCreated] = useState<Copy[]>()
  const save = useWrite(
    () =>
      unwrap(
        api.POST('/api/v1/gam/copies', {
          body: {
            edition_id: f.edition_id!,
            count: f.count,
            code: f.count === 1 ? f.code.trim() || null : null,
            home_shelf_zone_id: f.shelf ?? null,
            note: f.note.trim() || null
          }
        })
      ),
    [['gam']],
    t('已入库')
  )
  return (
    <Dialog
      visible
      width={600}
      header={t('入库')}
      onClose={onClose}
      confirmBtn={created ? t('完成') : t('入库')}
      confirmLoading={save.isPending}
      onConfirm={() => (created ? onClose() : f.edition_id && save.mutate(undefined, { onSuccess: setCreated }))}
    >
      {created ? (
        <Space direction='vertical'>
          <Typography.Text>{t('已入库 {{n}} 盒：', { n: created.length })}</Typography.Text>
          {created.map((c) => (
            <Typography.Text key={c.id} copyable>
              {c.code}
            </Typography.Text>
          ))}
          <Typography.Text theme='secondary'>{t('可以在库存详情里为每盒发放标签。')}</Typography.Text>
        </Space>
      ) : (
        <Space direction='vertical' style={{ width: '100%' }}>
          <Select
            label={t('作品：')}
            filterable
            value={titleId}
            options={titles.map((it) => ({ label: `${it.code} ${it.name}`, value: it.id }))}
            onChange={(v) => {
              setTitleId(String(v))
              setF({ ...f, edition_id: undefined })
            }}
          />
          <Select
            label={t('版本：')}
            value={f.edition_id}
            disabled={!title}
            placeholder={title && !title.editions.length ? t('这款作品还没有版本，请先在作品详情里新增') : ''}
            options={(title?.editions ?? []).map((e) => ({ label: `${e.code} ${e.name}（${e.language}）`, value: e.id }))}
            onChange={(v) => setF({ ...f, edition_id: String(v) })}
          />
          <InputNumber label={t('盒数：')} min={1} max={50} value={f.count} onChange={(v) => setF({ ...f, count: Number(v) })} />
          {f.count === 1 && <Input label={t('编号：')} placeholder={t('留空自动分配')} value={f.code} onChange={(v) => setF({ ...f, code: String(v) })} />}
          <Select label={t('归属货架层：')} clearable filterable value={f.shelf} options={layers.map((l) => ({ label: l.code, value: l.id }))} onChange={(v) => setF({ ...f, shelf: (v as string) || undefined })} />
          <Input label={t('备注：')} maxlength={200} value={f.note} onChange={(v) => setF({ ...f, note: String(v) })} />
        </Space>
      )}
    </Dialog>
  )
}

function CopyPanel({ id }: { id: string }) {
  const { t } = useT()
  const { data: c } = useQuery({
    queryKey: ['gam', 'copy', id],
    queryFn: () => unwrap(api.GET('/api/v1/gam/copies/{copy_id}', { params: { path: { copy_id: id } } }))
  })
  const { data: layers = [] } = useLayers()
  const [home, setHome] = useState<{ shelf?: string; note: string }>()
  const [next, setNext] = useState<{ status: ManualStatus; reason: string }>()
  const [epc, setEpc] = useState('')
  const [issued, setIssued] = useState<TagIssued>()
  const { can } = useSession()

  const update = useWrite(
    (x: CopyDetail) =>
      unwrap(
        api.PUT('/api/v1/gam/copies/{copy_id}', {
          params: { path: { copy_id: x.id } },
          body: { home_shelf_zone_id: home?.shelf ?? null, note: home?.note.trim() || null, version: x.version }
        })
      ),
    [['gam']]
  )
  const change = useWrite(
    (x: CopyDetail) =>
      unwrap(
        api.POST('/api/v1/gam/copies/{copy_id}/status', {
          params: { path: { copy_id: x.id } },
          body: { status: next!.status, reason: next!.reason.trim() || null, version: x.version }
        })
      ),
    [['gam']],
    t('状态已更新')
  )
  const issue = useWrite(
    (kind: 'NFC' | 'QR' | 'UHF') =>
      unwrap(api.POST('/api/v1/gam/copies/{copy_id}/tags', { params: { path: { copy_id: id } }, body: { kind, epc: kind === 'UHF' ? epc : null } })),
    [['gam']],
    t('已发放')
  )
  const revoke = useWrite(
    (tagId: string) => unwrap(api.POST('/api/v1/gam/tags/{tag_id}/revoke', { params: { path: { tag_id: tagId } } })),
    [['gam']],
    t('已撤销')
  )

  if (!c) return null
  const print = () => {
    if (!issued?.url) return
    const w = window.open('', '_blank')
    if (!w) return
    w.document.title = t('桌游 {{code}}', { code: c.code })
    w.document.body.innerHTML = `<div style="text-align:center;font-family:sans-serif">
      <h2>${c.title_name}</h2><img src="${qrDataUrl(issued.url, 8)}" /><p>${c.code}</p></div>`
    w.print()
  }
  const retired = c.status === 'RETIRED'

  const activeTags = c.tags.filter((x) => x.status === 'ACTIVE')
  return (
    <Detail>
      <DetailHead
        cover={c.title_cover_url ?? null}
        coverText={c.title_name.slice(0, 1)}
        code={c.code}
        title={c.title_name}
        status={<DictPill type='gam.copy_status' value={c.status} />}
        sub={`${c.edition_code} ${c.edition_name}（${c.language}）`}
        actions={
          !retired && (
            <Button variant='outline' onClick={() => setHome({ shelf: c.home_shelf_zone_id ?? undefined, note: c.note ?? '' })}>
              {t('改归属层 / 备注')}
            </Button>
          )
        }
        stats={[
          { label: t('当前位置'), value: c.table_code ? (c.status === 'ON_TABLE' ? c.table_code : t('原在 {{code}}', { code: c.table_code })) : c.status === 'ON_SHELF' ? t('货架') : '—' },
          { label: t('归属层'), value: c.home_shelf_code ?? t('未设置') },
          { label: t('有效标签'), value: activeTags.length ? activeTags.map((x) => x.kind).join(' · ') : t('无') }
        ]}
      />

      {(c.note || (!retired && TRANSITIONS[c.status].length > 0)) && (
        <Section title={t('状态与备注')}>
          {c.note && <InfoGrid items={[[t('备注'), c.note]]} />}
          {!retired && TRANSITIONS[c.status].length > 0 && (
            <div className='detail-toolbar' style={{ marginTop: c.note ? 12 : 0 }}>
              {TRANSITIONS[c.status].map((s) => (
                <Button key={s} variant='outline' theme={s === 'RETIRED' ? 'danger' : 'default'} onClick={() => setNext({ status: s, reason: '' })}>
                  {s === 'RETIRED' ? t('退役') : t('改为{{status}}', { status: dictLabel('gam.copy_status', s) })}
                </Button>
              ))}
            </div>
          )}
        </Section>
      )}

      {can('gam.catalog.manage') && <PurchaseSection copyId={c.id} />}
      <ManifestSection copy={c} />
      <MaintenanceSection copy={c} />

      <Section
        title={t('标签')}
        flush={c.tags.length > 0}
        extra={
          !retired && (
            <>
              <Button variant='text' onClick={() => issue.mutate('NFC', { onSuccess: setIssued })}>
                {t('发放 NFC')}
              </Button>
              <Button variant='text' onClick={() => issue.mutate('QR', { onSuccess: setIssued })}>
                {t('发放二维码')}
              </Button>
            </>
          )
        }
      >
        {!retired && (
          <div className='detail-toolbar detail-toolbar--pad'>
            <Input placeholder={t('UHF EPC（十六进制）')} value={epc} onChange={(v) => setEpc(String(v))} style={{ width: 240 }} />
            <Button variant='outline' disabled={!epc.trim()} onClick={() => issue.mutate('UHF', { onSuccess: () => setEpc('') })}>
              {t('登记 UHF')}
            </Button>
          </div>
        )}
        {c.tags.length === 0 ? (
          <Empty>{t('还没有发放标签；再次发放同类标签会让旧标签失效')}</Empty>
        ) : (
          <Table
            rowKey='id'
            size='small'
            data={c.tags}
            columns={[
              { colKey: 'kind', title: t('类型'), width: 70 },
              { colKey: 'epc', title: 'EPC', ellipsis: true, cell: ({ row }: { row: Schemas['TagOut'] }) => row.epc ?? '—' },
              { colKey: 'status', title: t('状态'), width: 110, cell: ({ row }: { row: Schemas['TagOut'] }) => (row.status === 'ACTIVE' ? <Pill tone='green'>{t('有效')}</Pill> : <Pill>{t('已撤销')}</Pill>) },
              { colKey: 'bound_at', title: t('发放时间'), cell: ({ row }: { row: Schemas['TagOut'] }) => fmtTime(row.bound_at) },
              {
                colKey: 'op',
                title: '',
                width: 70,
                align: 'right',
                cell: ({ row }: { row: Schemas['TagOut'] }) =>
                  row.status === 'ACTIVE' && (
                    <Popconfirm content={t('撤销后这个标签立即失效，确定？')} onConfirm={() => revoke.mutate(row.id)}>
                      <Button variant='text' theme='danger'>
                        {t('撤销')}
                      </Button>
                    </Popconfirm>
                  )
              }
            ]}
          />
        )}
      </Section>

      <Section title={t('位置历史')} flush={c.locations.length > 0}>
        {c.locations.length === 0 ? (
          <Empty>{t('暂无记录')}</Empty>
        ) : (
          <Table
            rowKey='from_at'
            size='small'
            data={c.locations}
            columns={[
              { colKey: 'location_code', title: t('位置'), cell: ({ row }: { row: Schemas['LocationOut'] }) => row.location_code ?? row.location_type },
              { colKey: 'from_at', title: t('开始'), cell: ({ row }: { row: Schemas['LocationOut'] }) => fmtTime(row.from_at) },
              { colKey: 'to_at', title: t('结束'), cell: ({ row }: { row: Schemas['LocationOut'] }) => (row.to_at ? fmtTime(row.to_at) : t('当前')) }
            ]}
          />
        )}
      </Section>

      <PlacementHistory copy={c} />

      <Dialog
        visible={!!home}
        header={t('归属层与备注')}
        onClose={() => setHome(undefined)}
        confirmLoading={update.isPending}
        onConfirm={() => update.mutate(c, { onSuccess: () => setHome(undefined) })}
      >
        {home && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Select label={t('归属货架层：')} clearable filterable value={home.shelf} options={layers.map((l) => ({ label: l.code, value: l.id }))} onChange={(v) => setHome({ ...home, shelf: (v as string) || undefined })} />
            <Input label={t('备注：')} maxlength={200} value={home.note} onChange={(v) => setHome({ ...home, note: String(v) })} />
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!next}
        header={next?.status === 'RETIRED' ? t('退役（不可恢复）') : t('改为{{status}}', { status: next ? dictLabel('gam.copy_status', next.status) : '' })}
        onClose={() => setNext(undefined)}
        confirmLoading={change.isPending}
        onConfirm={() => change.mutate(c, { onSuccess: () => setNext(undefined) })}
      >
        {next && (
          <Input
            label={next.status === 'RETIRED' ? t('原因（必填）：') : t('备注：')}
            maxlength={200}
            value={next.reason}
            onChange={(v) => setNext({ ...next, reason: String(v) })}
          />
        )}
      </Dialog>

      <Dialog
        visible={!!issued}
        header={issued ? t(issued.kind === 'NFC' ? N_('{{code}} 的 NFC 标签') : issued.kind === 'QR' ? N_('{{code}} 的二维码标签') : N_('{{code}} 的 UHF 标签'), { code: c.code }) : ''}
        cancelBtn={null}
        confirmBtn={issued?.kind === 'QR' ? t('打印') : t('完成')}
        onConfirm={() => (issued?.kind === 'QR' ? print() : setIssued(undefined))}
        onClose={() => setIssued(undefined)}
      >
        {issued?.url && (
          <Space direction='vertical'>
            {issued.kind === 'QR' && <Qr text={issued.url} />}
            <Typography.Text copyable>{issued.url}</Typography.Text>
            <Typography.Text theme='warning'>
              {t('链接只显示这一次，关掉后无法再查看；同一盒同类旧标签已失效。')}
              {issued.kind === 'NFC' ? t('请用写卡工具把链接写入 NFC 标签。') : ''}
            </Typography.Text>
          </Space>
        )}
      </Dialog>
    </Detail>
  )
}
