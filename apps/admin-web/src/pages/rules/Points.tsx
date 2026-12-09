import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Checkbox, Dialog, Input, InputNumber, Radio, Select, Space, Switch, Table, Tag, Textarea, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useTerms } from '../games/shared'
import { useWrite } from '../common'
import { artOf, BADGE_ART, badgeArtUri, DEFAULT_ART_BY_KIND, medalUri, TIER_NAMES, type BadgeArtName } from '@boardgame/badge-art'
import './points.css'

type Settings = Schemas['PointsSettings']
type Reward = Schemas['RewardOut']
type RewardForm = Schemas['RewardIn'] & { id?: string }
type Badge = Schemas['BadgeDef']

const LABEL = { display: 'inline-block', width: 220, textAlign: 'right' } as const
const FIELD = { display: 'inline-block', width: 64 } as const
const optNum = (v: unknown) => (v === undefined || v === null || v === '' ? null : Number(v))
const EARN: { on: keyof Settings; num: keyof Settings; label: string; suffix: string; help: string }[] = [
  { on: 'spend_enabled', num: 'spend_per_yuan', label: '消费得积分（每 1 元）', suffix: '分', help: '按时长费和商品的实付金额（含储值支付），不足 1 元舍去；充值不算；退款按比例扣回' },
  { on: 'visit_enabled', num: 'visit_points', label: '到店得积分（每营业日）', suffix: '分', help: '当天第一次入桌时发放' },
  { on: 'rating_enabled', num: 'rating_points', label: '评分得积分（每个作品）', suffix: '分', help: '每个作品只算第一次打分' },
  { on: 'referral_enabled', num: 'referral_points', label: '邀请新顾客（邀请人得）', suffix: '分', help: '被邀请人第一次付款后发给邀请人，每位新顾客只算一次' }
]
const EXPIRY: Record<string, string> = { ROLLING: '获得后 N 个月过期', YEAR_END: '每年 12 月 31 日清零', NEVER: '永不过期' }
export const BADGE_KIND: Record<string, string> = { TITLES_PLAYED: '玩过的作品数', VISITS: '到店天数', MECHANIC: '玩过某机制的作品数', RATINGS: '评分次数' }
const KIND_UNIT: Record<string, string> = { TITLES_PLAYED: '款', VISITS: '天', MECHANIC: '款', RATINGS: '次' }

/** 徽章奖章：外形、铜银金配色、级别装饰都由 @boardgame/badge-art 生成（与顾客端 C-22 同一套）；列表平涂，大图用光泽 */
export function TierMedal({ icon, kind, tier, levels, size = 40, sheen = false }: { icon?: string | null; kind: string; tier: number; levels: number; size?: number; sheen?: boolean }) {
  return <span className='tier-medal' style={{ width: size, height: size, backgroundImage: medalUri({ icon, kind, tier, levels, sheen }) }} />
}

const thresholdsOf = (b: Pick<Badge, 'threshold' | 'threshold_2' | 'threshold_3'>) => [b.threshold, b.threshold_2, b.threshold_3].filter((t): t is number => !!t)

/** 图案选择用的小圆章（只看图案，不分级） */
function Medal({ art, size = 36, off = false }: { art: BadgeArtName; size?: number; off?: boolean }) {
  const uri = badgeArtUri(art)
  return (
    <span className={`medal${off ? ' medal--off' : ''}`} style={{ width: size, height: size }} title={BADGE_ART[art].label}>
      <span className='medal__art' style={{ width: size * 0.56, height: size * 0.56, WebkitMaskImage: uri, maskImage: uri }} />
    </span>
  )
}

/** 积分与徽章（S18，MBR-11/12）：积分规则、兑换项、徽章定义。默认全部关闭；改规则不影响已发放的积分和已获得的徽章。 */
export function PointsRules() {
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <PointsSettingsForm />
      <Rewards />
      <Badges />
    </Space>
  )
}

function PointsSettingsForm() {
  const { data } = useQuery({ queryKey: ['points-settings'], queryFn: () => unwrap(api.GET('/api/v1/mbr/points/settings')) })
  const [form, setForm] = useState<Settings>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/mbr/points/settings', { body: form! })), [['points-settings']], '已保存')
  if (!form) return null
  const set = (patch: Partial<Settings>) => setForm({ ...form, ...patch })
  return (
    <>
      <Typography.Title level='h5'>积分规则</Typography.Title>
      <Space align='center'>
        <span style={LABEL}>启用积分：</span>
        <Switch value={form.enabled ?? false} onChange={(v) => set({ enabled: Boolean(v) })} />
        <Typography.Text theme='secondary'>关闭后不再发放，也不能兑换；已有积分保留</Typography.Text>
      </Space>
      {EARN.map((f) => (
        <Space key={f.on} align='center'>
          <span style={LABEL}>{f.label}：</span>
          <Switch value={Boolean(form[f.on])} onChange={(v) => set({ [f.on]: Boolean(v) })} />
          <InputNumber style={{ width: 140 }} min={1} max={100000} suffix={f.suffix} value={form[f.num] as number} onChange={(v) => set({ [f.num]: Number(v) || 1 })} />
          <Typography.Text theme='secondary'>{f.help}</Typography.Text>
        </Space>
      ))}
      <Space align='center'>
        <span style={LABEL}>评分每天最多得积分：</span>
        <InputNumber style={{ width: 140 }} min={1} max={100} suffix='次' value={form.rating_daily_limit} onChange={(v) => set({ rating_daily_limit: Number(v) || 1 })} />
      </Space>
      <Space align='center'>
        <span style={LABEL}>有效期：</span>
        <Radio.Group value={form.expiry_mode} onChange={(v) => set({ expiry_mode: v as Settings['expiry_mode'] })}>
          {Object.entries(EXPIRY).map(([value, label]) => (
            <Radio key={value} value={value}>
              {label}
            </Radio>
          ))}
        </Radio.Group>
        {form.expiry_mode === 'ROLLING' && (
          <InputNumber style={{ width: 140 }} min={1} max={120} suffix='个月' value={form.expiry_months} onChange={(v) => set({ expiry_months: Number(v) || 1 })} />
        )}
      </Space>
      <Space align='center'>
        <span style={LABEL}>商品兑换单保留：</span>
        <InputNumber style={{ width: 140 }} min={1} max={90} suffix='天' value={form.redeem_hold_days} onChange={(v) => set({ redeem_hold_days: Number(v) || 1 })} />
        <Typography.Text theme='secondary'>到期未领取自动取消，积分退回</Typography.Text>
      </Space>
      <Typography.Text theme='secondary'>改有效期只影响之后获得的积分；先获得的积分先用。手动调整积分在"用户"详情里办理。</Typography.Text>
      <div>
        <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
          保存积分规则
        </Button>
      </div>
    </>
  )
}

function Rewards() {
  const { data = [] } = useQuery({ queryKey: ['points-rewards'], queryFn: () => unwrap(api.GET('/api/v1/mbr/points/rewards/admin')) })
  const { data: templates = [] } = useQuery({ queryKey: ['coupon-templates'], queryFn: () => unwrap(api.GET('/api/v1/txn/admin/coupon-templates')) })
  const { data: products = [] } = useQuery({ queryKey: ['products'], queryFn: () => unwrap(api.GET('/api/v1/txn/admin/products')) })
  const [form, setForm] = useState<RewardForm>()
  const save = useWrite(
    ({ id, ...body }: RewardForm) =>
      id
        ? unwrap(api.PUT('/api/v1/mbr/points/rewards/{reward_id}', { params: { path: { reward_id: id } }, body }))
        : unwrap(api.POST('/api/v1/mbr/points/rewards', { body })),
    [['points-rewards']]
  )
  const edit = (r?: Reward) =>
    setForm(
      r
        ? { ...r, kind: r.kind as RewardForm['kind'] }
        : { name: '', cost: 100, kind: 'COUPON', coupon_template_id: null, product_id: null, stock: null, per_user_limit: null, active: true, sort: 0 }
    )

  return (
    <>
      <Typography.Title level='h5'>积分兑换</Typography.Title>
      <div>
        <Button variant='outline' onClick={() => edit()}>
          新建兑换项
        </Button>
      </div>
      <Table
        rowKey='id'
        size='small'
        data={data}
        empty='还没有兑换项'
        columns={[
          { colKey: 'name', title: '名称' },
          { colKey: 'kind', title: '兑换', width: 220, cell: ({ row }) => `${row.kind === 'COUPON' ? '优惠券' : '商品'}：${row.target_name ?? '—'}` },
          { colKey: 'cost', title: '所需积分', width: 100 },
          { colKey: 'stock', title: '库存', width: 80, cell: ({ row }) => row.stock ?? '不限' },
          { colKey: 'per_user_limit', title: '每人限兑', width: 90, cell: ({ row }) => row.per_user_limit ?? '不限' },
          { colKey: 'active', title: '状态', width: 80, cell: ({ row }) => (row.active ? <Tag theme='success'>在用</Tag> : <Tag>停用</Tag>) },
          {
            colKey: 'op',
            title: '',
            width: 80,
            cell: ({ row }) => (
              <Button variant='text' onClick={() => edit(row)}>
                编辑
              </Button>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        优惠券兑换后直接发到顾客账户；商品兑换生成 6 位兑换码，顾客到店出示，店员在"更多 → 积分兑换核销"办理。抵扣台费请建一张满减券再设为兑换项。
      </Typography.Text>
      <Dialog
        visible={!!form}
        width={560}
        header={form?.id ? '编辑兑换项' : '新建兑换项'}
        confirmBtn={{ content: '保存', loading: save.isPending }}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
        onClose={() => setForm(undefined)}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Space align='center'>
              <span style={FIELD}>名称</span>
              <Input style={{ width: 348 }} placeholder='如"10 元台费券"' maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            </Space>
            <Space align='center'>
              <span style={FIELD}>兑换</span>
              <Select
                style={{ width: 100 }}
                value={form.kind}
                onChange={(v) => setForm({ ...form, kind: v as RewardForm['kind'] })}
                options={[
                  { value: 'COUPON', label: '优惠券' },
                  { value: 'PRODUCT', label: '商品' }
                ]}
              />
              {form.kind === 'COUPON' ? (
                <Select
                  style={{ width: 240 }}
                  placeholder='选择券模板'
                  value={form.coupon_template_id ?? undefined}
                  onChange={(v) => setForm({ ...form, coupon_template_id: v as string })}
                  options={templates.map((t) => ({ value: t.id, label: t.name }))}
                />
              ) : (
                <Select
                  style={{ width: 240 }}
                  placeholder='选择商品'
                  filterable
                  value={form.product_id ?? undefined}
                  onChange={(v) => setForm({ ...form, product_id: v as string })}
                  options={products.map((p) => ({ value: p.id, label: p.name }))}
                />
              )}
            </Space>
            <Space align='center'>
              <span style={FIELD}>所需积分</span>
              <InputNumber style={{ width: 160 }} min={1} max={1000000} suffix='分' value={form.cost} onChange={(v) => setForm({ ...form, cost: Number(v) || 1 })} />
            </Space>
            <Space align='center'>
              <span style={FIELD}>库存</span>
              <InputNumber style={{ width: 160 }} min={0} placeholder='不限' value={form.stock ?? undefined} onChange={(v) => setForm({ ...form, stock: optNum(v) })} />
              <Typography.Text theme='secondary'>空表示不限</Typography.Text>
            </Space>
            <Space align='center'>
              <span style={FIELD}>每人限兑</span>
              <InputNumber style={{ width: 160 }} min={1} placeholder='不限' value={form.per_user_limit ?? undefined} onChange={(v) => setForm({ ...form, per_user_limit: optNum(v) })} />
              <Typography.Text theme='secondary'>空表示不限</Typography.Text>
            </Space>
            <Space align='center'>
              <span style={FIELD}>排序</span>
              <InputNumber style={{ width: 160 }} min={0} max={9999} value={form.sort} onChange={(v) => setForm({ ...form, sort: Number(v) || 0 })} />
              <Typography.Text theme='secondary'>小的在前</Typography.Text>
            </Space>
            <Checkbox checked={form.active} onChange={(v) => setForm({ ...form, active: v })}>
              在用（停用后顾客看不到）
            </Checkbox>
          </Space>
        )}
      </Dialog>
    </>
  )
}

function Badges() {
  const { data } = useQuery({ queryKey: ['badge-settings'], queryFn: () => unwrap(api.GET('/api/v1/mbr/badges/settings')) })
  const { data: terms = [] } = useTerms()
  const mechanics = terms.filter((t) => t.kind === 'MECHANIC' && t.active)
  const [form, setForm] = useState<Badge & { index: number }>()
  const badges = data?.badges ?? []
  const save = useWrite((list: Badge[]) => unwrap(api.PUT('/api/v1/mbr/badges/settings', { body: { badges: list } })), [['badge-settings']], '已保存')
  const submit = () => {
    if (!form) return
    const { index, ...b } = form
    const list = index < 0 ? [...badges, b] : badges.map((x, i) => (i === index ? b : x))
    save.mutate(list, { onSuccess: () => setForm(undefined) })
  }

  return (
    <>
      <Typography.Title level='h5'>徽章</Typography.Title>
      <div>
        <Button
          variant='outline'
          onClick={() => setForm({ index: -1, code: '', name: '', description: '', kind: 'TITLES_PLAYED', threshold: 10, threshold_2: null, threshold_3: null, mechanic: null, icon: null, active: true })}
        >
          新建徽章
        </Button>
      </div>
      <Table
        rowKey='code'
        size='small'
        data={badges}
        empty='还没有徽章'
        columns={[
          {
            colKey: 'icon',
            title: '',
            width: 56,
            cell: ({ row }) => {
              const n = thresholdsOf(row).length
              return <TierMedal icon={row.icon} kind={row.kind} tier={row.active ? n : 0} levels={n} />
            }
          },
          { colKey: 'name', title: '名称', width: 120 },
          { colKey: 'description', title: '说明' },
          {
            colKey: 'kind',
            title: '达成条件',
            width: 240,
            cell: ({ row }) =>
              `${row.kind === 'MECHANIC' ? `玩过「${row.mechanic ?? '未选机制'}」的作品` : BADGE_KIND[row.kind]} ≥ ${thresholdsOf(row).join(' / ')} ${KIND_UNIT[row.kind]}`
          },
          { colKey: 'active', title: '状态', width: 80, cell: ({ row }) => (row.active ? <Tag theme='success'>在用</Tag> : <Tag>停用</Tag>) },
          {
            colKey: 'op',
            title: '',
            width: 80,
            cell: ({ row, rowIndex }) => (
              <Button variant='text' onClick={() => setForm({ ...row, index: rowIndex })}>
                编辑
              </Button>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        徽章最多分三级（铜、银、金），达到哪一级的门槛就升到哪一级；只设一级门槛就是单级徽章（主色）。获得后永久保留，级别只升不降；改门槛或停用不会收回。玩过的作品按在桌登记和对局记录统计。
      </Typography.Text>
      <Dialog
        visible={!!form}
        width={560}
        header={form && form.index >= 0 ? '编辑徽章' : '新建徽章'}
        confirmBtn={{ content: '保存', loading: save.isPending }}
        onConfirm={submit}
        onClose={() => setForm(undefined)}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Space>
              <Input
                style={{ width: 200 }}
                placeholder='编号，如 EXPLORER'
                maxlength={32}
                disabled={form.index >= 0}
                value={form.code}
                onChange={(v) => setForm({ ...form, code: String(v).toUpperCase() })}
              />
              <Input style={{ width: 200 }} placeholder='名称' maxlength={16} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            </Space>
            <Textarea placeholder='说明（顾客可见）' maxlength={60} value={form.description ?? ''} onChange={(v) => setForm({ ...form, description: String(v) })} />
            <Space align='center'>
              <Select
                style={{ width: 180 }}
                value={form.kind}
                onChange={(v) => setForm({ ...form, kind: v as Badge['kind'] })}
                options={Object.entries(BADGE_KIND).map(([value, label]) => ({ value, label }))}
              />
              {form.kind === 'MECHANIC' && (
                <Select
                  style={{ width: 130 }}
                  placeholder='选择机制'
                  value={form.mechanic ?? undefined}
                  onChange={(v) => setForm({ ...form, mechanic: v as string })}
                  options={mechanics.map((t) => ({ value: t.name, label: t.name }))}
                />
              )}
            </Space>
            <div className='tier-inputs'>
              {([
                ['threshold', 1],
                ['threshold_2', 2],
                ['threshold_3', 3]
              ] as const).map(([key, lv]) => (
                <label key={key} className='tier-inputs__item'>
                  <span>{TIER_NAMES[lv]}级门槛{lv > 1 ? '（可选）' : ''}</span>
                  <InputNumber
                    theme='normal'
                    style={{ width: '100%' }}
                    min={lv}
                    max={10000}
                    suffix={KIND_UNIT[form.kind]}
                    disabled={lv === 3 && !form.threshold_2}
                    value={form[key] ?? undefined}
                    onChange={(v) =>
                      setForm(
                        lv === 1
                          ? { ...form, threshold: Number(v) || 1 }
                          : { ...form, [key]: Number(v) || null, ...(lv === 2 && !Number(v) ? { threshold_3: null } : {}) }
                      )
                    }
                  />
                </label>
              ))}
            </div>
            <div className='tier-preview'>
              {thresholdsOf(form).map((t, i) => (
                <span key={i} className='tier-preview__item'>
                  <TierMedal icon={form.icon} kind={form.kind} tier={i + 1} levels={thresholdsOf(form).length} size={56} />
                  {thresholdsOf(form).length > 1 ? `${TIER_NAMES[i + 1]}级` : '单级'} · {t} {KIND_UNIT[form.kind]}
                </span>
              ))}
              <span className='tier-preview__item'>
                <TierMedal icon={form.icon} kind={form.kind} tier={0} levels={thresholdsOf(form).length} size={56} />
                未获得
              </span>
            </div>
            <Typography.Text theme='secondary'>图案（不选时按类型用默认图案：{BADGE_ART[DEFAULT_ART_BY_KIND[form.kind] ?? 'star'].label}）</Typography.Text>
            <div className='art-picker'>
              {(Object.keys(BADGE_ART) as BadgeArtName[]).map((name) => (
                <span
                  key={name}
                  className={`art-picker__item${artOf(form.icon, form.kind) === name ? ' is-on' : ''}`}
                  title={BADGE_ART[name].hint}
                  onClick={() => setForm({ ...form, icon: name })}
                >
                  <Medal art={name} size={32} off={artOf(form.icon, form.kind) !== name} />
                  {BADGE_ART[name].label}
                </span>
              ))}
            </div>
            <Checkbox checked={form.active ?? false} onChange={(v) => setForm({ ...form, active: v })}>
              在用（停用后顾客看不到，也不再发放）
            </Checkbox>
          </Space>
        )}
      </Dialog>
    </>
  )
}
