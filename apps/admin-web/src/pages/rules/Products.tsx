import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Checkbox, Dialog, Input, InputNumber, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { fenToYuan, yuan, yuanToFen } from '../../money'
import { useWrite } from '../common'
import { N_, useT } from '../../i18n'

type Category = Schemas['CategoryOut']
type Product = Schemas['CatalogProductOut']
type CategoryForm = Schemas['CategoryIn'] & { id?: string; version?: number }
interface ProductForm {
  id?: string
  version?: number
  category_id: string
  code: string
  name: string
  price: string
  status: 'ON_SALE' | 'OFF_SALE'
  sort: number
  description: string
}

const TIMING: Record<string, string> = { AT_CHECKOUT: N_('挂到结账'), IMMEDIATE: N_('下单即付') }
const NEW_CATEGORY: CategoryForm = {
  name: '',
  sort: 0,
  pay_timing: 'AT_CHECKOUT',
  wallet_allowed: true,
  member_discount_allowed: true,
  wallet_discount_allowed: true,
  active: true
}

/** 商品（TXN-04）：分类决定付款时机和能否用储值 / 会员折扣 / 储值折扣；商品只管名称、价格和上下架。 */
export function Products() {
  const { t } = useT()
  const { data: categories = [] } = useQuery({
    queryKey: ['product-categories'],
    queryFn: () => unwrap(api.GET('/api/v1/txn/admin/product-categories'))
  })
  const { data: products = [] } = useQuery({
    queryKey: ['products'],
    queryFn: () => unwrap(api.GET('/api/v1/txn/admin/products'))
  })
  const [cat, setCat] = useState<CategoryForm>()
  const [prod, setProd] = useState<ProductForm>()

  const saveCat = useWrite(
    ({ id, version, ...body }: CategoryForm) =>
      id
        ? unwrap(api.PUT('/api/v1/txn/admin/product-categories/{category_id}', { params: { path: { category_id: id } }, body: { ...body, version: version as number } }))
        : unwrap(api.POST('/api/v1/txn/admin/product-categories', { body })),
    [['product-categories']]
  )
  const saveProd = useWrite(
    async ({ id, version, price, description, ...rest }: ProductForm) => {
      const price_fen = yuanToFen(price)
      if (!price_fen) throw new Error(t('价格格式不对'))
      const body = { ...rest, price_fen, description: description.trim() || null }
      return id
        ? unwrap(api.PUT('/api/v1/txn/admin/products/{product_id}', { params: { path: { product_id: id } }, body: { ...body, version: version as number } }))
        : unwrap(api.POST('/api/v1/txn/admin/products', { body }))
    },
    [['products']]
  )
  const catName = (id: string) => categories.find((c) => c.id === id)?.name ?? '—'
  const editProduct = (p?: Product) =>
    setProd(
      p
        ? { ...p, price: fenToYuan(p.price_fen), status: p.status as ProductForm['status'], description: p.description ?? '' }
        : { category_id: categories[0]?.id ?? '', code: '', name: '', price: '', status: 'ON_SALE', sort: 0, description: '' }
    )

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <Typography.Title level='h5'>{t('分类')}</Typography.Title>
        <Button variant='outline' onClick={() => setCat({ ...NEW_CATEGORY })}>
          {t('新建分类')}
        </Button>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={categories}
        columns={[
          { colKey: 'name', title: t('名称') },
          { colKey: 'pay_timing', title: t('付款时机'), width: 110, cell: ({ row }) => t(TIMING[row.pay_timing] ?? row.pay_timing) },
          { colKey: 'wallet_allowed', title: t('可用储值'), width: 90, cell: ({ row }) => (row.wallet_allowed ? t('是') : t('否')) },
          { colKey: 'member_discount_allowed', title: t('会员折扣'), width: 90, cell: ({ row }) => (row.member_discount_allowed ? t('是') : t('否')) },
          { colKey: 'wallet_discount_allowed', title: t('储值折扣'), width: 90, cell: ({ row }) => (row.wallet_discount_allowed ? t('是') : t('否')) },
          { colKey: 'sort', title: t('排序'), width: 70 },
          { colKey: 'active', title: t('状态'), width: 110, cell: ({ row }) => (row.active ? <Tag theme='success'>{t('在用')}</Tag> : <Tag>{t('停用')}</Tag>) },
          {
            colKey: 'op',
            title: '',
            width: 80,
            cell: ({ row }) => (
              <Button variant='text' onClick={() => setCat({ ...(row as Category), pay_timing: row.pay_timing as CategoryForm['pay_timing'] })}>
                {t('编辑')}
              </Button>
            )
          }
        ]}
      />
      <Space align='center'>
        <Typography.Title level='h5'>{t('商品')}</Typography.Title>
        <Button variant='outline' disabled={!categories.length} onClick={() => editProduct()}>
          {t('新建商品')}
        </Button>
      </Space>
      <Table
        rowKey='id'
        size='small'
        data={products}
        columns={[
          { colKey: 'code', title: t('编码'), width: 100 },
          { colKey: 'name', title: t('名称') },
          { colKey: 'category_id', title: t('分类'), width: 120, cell: ({ row }) => catName(row.category_id) },
          { colKey: 'price_fen', title: t('价格'), width: 100, cell: ({ row }) => yuan(row.price_fen) },
          { colKey: 'sort', title: t('排序'), width: 70 },
          {
            colKey: 'status',
            title: t('状态'),
            width: 110,
            cell: ({ row }) => (row.status === 'ON_SALE' ? <Tag theme='success'>{t('在售')}</Tag> : <Tag>{t('下架')}</Tag>)
          },
          {
            colKey: 'op',
            title: '',
            width: 80,
            cell: ({ row }) => (
              <Button variant='text' onClick={() => editProduct(row)}>
                {t('编辑')}
              </Button>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>{t('价格改动只影响之后的点单；已点的单按点单时的价格结账。')}</Typography.Text>

      <Dialog
        visible={!!cat}
        header={cat?.id ? t('编辑分类') : t('新建分类')}
        confirmBtn={{ content: t('保存'), loading: saveCat.isPending }}
        onConfirm={() => cat && saveCat.mutate(cat, { onSuccess: () => setCat(undefined) })}
        onClose={() => setCat(undefined)}
      >
        {cat && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Input placeholder={t('名称')} maxlength={32} value={cat.name} onChange={(v) => setCat({ ...cat, name: String(v) })} />
            <Space align='center'>
              <span>{t('付款时机')}</span>
              <Select
                style={{ width: 160 }}
                value={cat.pay_timing}
                onChange={(v) => setCat({ ...cat, pay_timing: v as CategoryForm['pay_timing'] })}
                options={Object.entries(TIMING).map(([value, label]) => ({ value, label: t(label) }))}
              />
              <span>{t('排序')}</span>
              <InputNumber min={0} max={9999} value={cat.sort} onChange={(v) => setCat({ ...cat, sort: Number(v) || 0 })} />
            </Space>
            <Checkbox checked={cat.wallet_allowed} onChange={(v) => setCat({ ...cat, wallet_allowed: v })}>
              {t('可以用储值付')}
            </Checkbox>
            <Checkbox checked={cat.member_discount_allowed} onChange={(v) => setCat({ ...cat, member_discount_allowed: v })}>
              {t('享受会员卡商品折扣')}
            </Checkbox>
            <Checkbox checked={cat.wallet_discount_allowed} onChange={(v) => setCat({ ...cat, wallet_discount_allowed: v })}>
              {t('享受储值支付折扣')}
            </Checkbox>
            <Checkbox checked={cat.active} onChange={(v) => setCat({ ...cat, active: v })}>
              {t('在用（停用后顾客看不到这个分类）')}
            </Checkbox>
          </Space>
        )}
      </Dialog>

      <Dialog
        visible={!!prod}
        header={prod?.id ? t('编辑商品') : t('新建商品')}
        confirmBtn={{ content: t('保存'), loading: saveProd.isPending }}
        onConfirm={() => prod && saveProd.mutate(prod, { onSuccess: () => setProd(undefined) })}
        onClose={() => setProd(undefined)}
      >
        {prod && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Select
              value={prod.category_id}
              onChange={(v) => setProd({ ...prod, category_id: v as string })}
              options={categories.map((c) => ({ value: c.id, label: c.name }))}
            />
            <Space>
              <Input placeholder={t('编码')} maxlength={32} value={prod.code} onChange={(v) => setProd({ ...prod, code: String(v) })} />
              <Input placeholder={t('名称')} maxlength={32} value={prod.name} onChange={(v) => setProd({ ...prod, name: String(v) })} />
            </Space>
            <Space align='center'>
              <Input style={{ width: 140 }} suffix={t('元')} placeholder={t('价格')} value={prod.price} onChange={(v) => setProd({ ...prod, price: String(v) })} />
              <span>{t('排序')}</span>
              <InputNumber min={0} max={9999} value={prod.sort} onChange={(v) => setProd({ ...prod, sort: Number(v) || 0 })} />
              <Select
                style={{ width: 100 }}
                value={prod.status}
                onChange={(v) => setProd({ ...prod, status: v as ProductForm['status'] })}
                options={[
                  { value: 'ON_SALE', label: t('在售') },
                  { value: 'OFF_SALE', label: t('下架') }
                ]}
              />
            </Space>
            <Input placeholder={t('说明（可选）')} maxlength={200} value={prod.description} onChange={(v) => setProd({ ...prod, description: String(v) })} />
          </Space>
        )}
      </Dialog>
    </Space>
  )
}
