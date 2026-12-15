import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Checkbox, Dialog, Input, InputNumber, Radio, Select, Space, Switch, Table, Tag, Textarea, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useTerms } from '../games/shared'
import { useWrite } from '../common'
import { N_, useT } from '../../i18n'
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
  { on: 'spend_enabled', num: 'spend_per_yuan', label: N_('消费得积分（每 1 元）'), suffix: N_('分'), help: N_('按时长费和商品的实付金额（含储值支付），不足 1 元舍去；充值不算；退款按比例扣回') },
  { on: 'visit_enabled', num: 'visit_points', label: N_('到店得积分（每营业日）'), suffix: N_('分'), help: N_('当天第一次入桌时发放') },
  { on: 'rating_enabled', num: 'rating_points', label: N_('评分得积分（每个作品）'), suffix: N_('分'), help: N_('每个作品只算第一次打分') },
  { on: 'referral_enabled', num: 'referral_points', label: N_('邀请新顾客（邀请人得）'), suffix: N_('分'), help: N_('被邀请人第一次付款后发给邀请人，每位新顾客只算一次') }
]
const EXPIRY: Record<string, string> = { ROLLING: N_('获得后 N 个月过期'), YEAR_END: N_('每年 12 月 31 日清零'), NEVER: N_('永不过期') }
export const BADGE_KIND: Record<string, string> = { TITLES_PLAYED: N_('玩过的作品数'), VISITS: N_('到店天数'), MECHANIC: N_('玩过某机制的作品数'), RATINGS: N_('评分次数') }
const KIND_UNIT: Record<string, string> = { TITLES_PLAYED: N_('款'), VISITS: N_('天'), MECHANIC: N_('款'), RATINGS: N_('次') }

/** 徽章奖章：外形、铜银金配色、级别装饰都由 @boardgame/badge-art 生成（与顾客端 C-22 同一套）；列表平涂，大图用光泽 */
export function TierMedal({ icon, kind, tier, levels, size = 40, sheen = false }: { icon?: string | null; kind: string; tier: number; levels: number; size?: number; sheen?: boolean }) {
  return <span className='tier-medal' style={{ width: size, height: size, backgroundImage: medalUri({ icon, kind, tier, levels, sheen }) }} />
}

const thresholdsOf = (b: Pick<Badge, 'threshold' | 'threshold_2' | 'threshold_3'>) => [b.threshold, b.threshold_2, b.threshold_3].filter((x): x is number => !!x)

/** 图案选择用的小圆章（只看图案，不分级） */
function Medal({ art, size = 36, off = false }: { art: BadgeArtName; size?: number; off?: boolean }) {
  const { t } = useT()
  const uri = badgeArtUri(art)
  return (
    <span className={`medal${off ? ' medal--off' : ''}`} style={{ width: size, height: size }} title={t(BADGE_ART[art].label)}>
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
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['points-settings'], queryFn: () => unwrap(api.GET('/api/v1/mbr/points/settings')) })
  const [form, setForm] = useState<Settings>()
  useEffect(() => {
    if (data) setForm(data)
  }, [data])
  const save = useWrite(() => unwrap(api.PUT('/api/v1/mbr/points/settings', { body: form! })), [['points-settings']], t('已保存'))
  if (!form) return null
  const set = (patch: Partial<Settings>) => setForm({ ...form, ...patch })
  return (
    <>
      <Typography.Title level='h5'>{t('积分规则')}</Typography.Title>
      <Space align='center'>
        <span style={LABEL}>{t('启用积分')}：</span>
        <Switch value={form.enabled ?? false} onChange={(v) => set({ enabled: Boolean(v) })} />
        <Typography.Text theme='secondary'>{t('关闭后不再发放，也不能兑换；已有积分保留')}</Typography.Text>
      </Space>
      {EARN.map((f) => (
        <Space key={f.on} align='center'>
          <span style={LABEL}>{t(f.label)}：</span>
          <Switch value={Boolean(form[f.on])} onChange={(v) => set({ [f.on]: Boolean(v) })} />
          <InputNumber style={{ width: 140 }} min={1} max={100000} suffix={t(f.suffix)} value={form[f.num] as number} onChange={(v) => set({ [f.num]: Number(v) || 1 })} />
          <Typography.Text theme='secondary'>{t(f.help)}</Typography.Text>
        </Space>
      ))}
      <Space align='center'>
        <span style={LABEL}>{t('评分每天最多得积分')}：</span>
        <InputNumber style={{ width: 140 }} min={1} max={100} suffix={t('次')} value={form.rating_daily_limit} onChange={(v) => set({ rating_daily_limit: Number(v) || 1 })} />
      </Space>
      <Space align='center'>
        <span style={LABEL}>{t('有效期')}：</span>
        <Radio.Group value={form.expiry_mode} onChange={(v) => set({ expiry_mode: v as Settings['expiry_mode'] })}>
          {Object.entries(EXPIRY).map(([value, label]) => (
            <Radio key={value} value={value}>
              {t(label)}
            </Radio>
          ))}
        </Radio.Group>
        {form.expiry_mode === 'ROLLING' && (
          <InputNumber style={{ width: 140 }} min={1} max={120} suffix={t('个月')} value={form.expiry_months} onChange={(v) => set({ expiry_months: Number(v) || 1 })} />
        )}
      </Space>
      <Space align='center'>
        <span style={LABEL}>{t('商品兑换单保留')}：</span>
        <InputNumber style={{ width: 140 }} min={1} max={90} suffix={t('天')} value={form.redeem_hold_days} onChange={(v) => set({ redeem_hold_days: Number(v) || 1 })} />
        <Typography.Text theme='secondary'>{t('到期未领取自动取消，积分退回')}</Typography.Text>
      </Space>
      <Space align='center'>
        <span style={LABEL}>{t('即将过期提醒窗口')}：</span>
        <InputNumber style={{ width: 140 }} min={1} max={90} suffix={t('天')} value={form.expiring_days} onChange={(v) => set({ expiring_days: Number(v) || 1 })} />
        <Typography.Text theme='secondary'>{t('允许 1~90 天；顾客积分页显示这个窗口内将过期的积分')}</Typography.Text>
      </Space>
      <Typography.Text theme='secondary'>{t('改有效期只影响之后获得的积分；先获得的积分先用。手动调整积分在"用户"详情里办理。')}</Typography.Text>
      <div>
        <Button theme='primary' loading={save.isPending} onClick={() => save.mutate(undefined)}>
          {t('保存积分规则')}
        </Button>
      </div>
    </>
  )
}

function Rewards() {
  const { t } = useT()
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
      <Typography.Title level='h5'>{t('积分兑换')}</Typography.Title>
      <div>
        <Button variant='outline' onClick={() => edit()}>
          {t('新建兑换项')}
        </Button>
      </div>
      <Table
        rowKey='id'
        size='small'
        data={data}
        empty={t('还没有兑换项')}
        columns={[
          { colKey: 'name', title: t('名称') },
          { colKey: 'kind', title: t('兑换'), width: 220, cell: ({ row }) => t('{{kind}}：{{target}}', { kind: row.kind === 'COUPON' ? t('优惠券') : t('商品'), target: row.target_name ?? '—' }) },
          { colKey: 'cost', title: t('所需积分'), width: 100 },
          { colKey: 'stock', title: t('库存'), width: 80, cell: ({ row }) => row.stock ?? t('不限') },
          { colKey: 'per_user_limit', title: t('每人限兑'), width: 90, cell: ({ row }) => row.per_user_limit ?? t('不限') },
          { colKey: 'active', title: t('状态'), width: 110, cell: ({ row }) => (row.active ? <Tag theme='success'>{t('在用')}</Tag> : <Tag>{t('停用')}</Tag>) },
          {
            colKey: 'op',
            title: '',
            width: 80,
            cell: ({ row }) => (
              <Button variant='text' onClick={() => edit(row)}>
                {t('编辑')}
              </Button>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        {t('优惠券兑换后直接发到顾客账户；商品兑换生成 6 位兑换码，顾客到店出示，店员在"更多 → 积分兑换核销"办理。抵扣台费请建一张满减券再设为兑换项。')}
      </Typography.Text>
      <Dialog
        visible={!!form}
        width={560}
        header={form?.id ? t('编辑兑换项') : t('新建兑换项')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onConfirm={() => form && save.mutate(form, { onSuccess: () => setForm(undefined) })}
        onClose={() => setForm(undefined)}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Space align='center'>
              <span style={FIELD}>{t('名称')}</span>
              <Input style={{ width: 348 }} placeholder={t('如"10 元台费券"')} maxlength={32} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            </Space>
            <Space align='center'>
              <span style={FIELD}>{t('兑换')}</span>
              <Select
                style={{ width: 100 }}
                value={form.kind}
                onChange={(v) => setForm({ ...form, kind: v as RewardForm['kind'] })}
                options={[
                  { value: 'COUPON', label: t('优惠券') },
                  { value: 'PRODUCT', label: t('商品') }
                ]}
              />
              {form.kind === 'COUPON' ? (
                <Select
                  style={{ width: 240 }}
                  placeholder={t('选择券模板')}
                  value={form.coupon_template_id ?? undefined}
                  onChange={(v) => setForm({ ...form, coupon_template_id: v as string })}
                  options={templates.map((tp) => ({ value: tp.id, label: tp.name }))}
                />
              ) : (
                <Select
                  style={{ width: 240 }}
                  placeholder={t('选择商品')}
                  filterable
                  value={form.product_id ?? undefined}
                  onChange={(v) => setForm({ ...form, product_id: v as string })}
                  options={products.map((p) => ({ value: p.id, label: p.name }))}
                />
              )}
            </Space>
            <Space align='center'>
              <span style={FIELD}>{t('所需积分')}</span>
              <InputNumber style={{ width: 160 }} min={1} max={1000000} suffix={t('分')} value={form.cost} onChange={(v) => setForm({ ...form, cost: Number(v) || 1 })} />
            </Space>
            <Space align='center'>
              <span style={FIELD}>{t('库存')}</span>
              <InputNumber style={{ width: 160 }} min={0} placeholder={t('不限')} value={form.stock ?? undefined} onChange={(v) => setForm({ ...form, stock: optNum(v) })} />
              <Typography.Text theme='secondary'>{t('空表示不限')}</Typography.Text>
            </Space>
            <Space align='center'>
              <span style={FIELD}>{t('每人限兑')}</span>
              <InputNumber style={{ width: 160 }} min={1} placeholder={t('不限')} value={form.per_user_limit ?? undefined} onChange={(v) => setForm({ ...form, per_user_limit: optNum(v) })} />
              <Typography.Text theme='secondary'>{t('空表示不限')}</Typography.Text>
            </Space>
            <Space align='center'>
              <span style={FIELD}>{t('排序')}</span>
              <InputNumber style={{ width: 160 }} min={0} max={9999} value={form.sort} onChange={(v) => setForm({ ...form, sort: Number(v) || 0 })} />
              <Typography.Text theme='secondary'>{t('小的在前')}</Typography.Text>
            </Space>
            <Checkbox checked={form.active} onChange={(v) => setForm({ ...form, active: v })}>
              {t('在用（停用后顾客看不到）')}
            </Checkbox>
          </Space>
        )}
      </Dialog>
    </>
  )
}

function Badges() {
  const { t } = useT()
  const { data } = useQuery({ queryKey: ['badge-settings'], queryFn: () => unwrap(api.GET('/api/v1/mbr/badges/settings')) })
  const { data: terms = [] } = useTerms()
  const mechanics = terms.filter((tm) => tm.kind === 'MECHANIC' && tm.active)
  const [form, setForm] = useState<Badge & { index: number }>()
  const badges = data?.badges ?? []
  const save = useWrite((list: Badge[]) => unwrap(api.PUT('/api/v1/mbr/badges/settings', { body: { badges: list } })), [['badge-settings']], t('已保存'))
  const submit = () => {
    if (!form) return
    const { index, ...b } = form
    const list = index < 0 ? [...badges, b] : badges.map((x, i) => (i === index ? b : x))
    save.mutate(list, { onSuccess: () => setForm(undefined) })
  }

  return (
    <>
      <Typography.Title level='h5'>{t('徽章')}</Typography.Title>
      <div>
        <Button
          variant='outline'
          onClick={() => setForm({ index: -1, code: '', name: '', description: '', kind: 'TITLES_PLAYED', threshold: 10, threshold_2: null, threshold_3: null, mechanic: null, icon: null, active: true })}
        >
          {t('新建徽章')}
        </Button>
      </div>
      <Table
        rowKey='code'
        size='small'
        data={badges}
        empty={t('还没有徽章')}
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
          { colKey: 'name', title: t('名称'), width: 120 },
          { colKey: 'description', title: t('说明') },
          {
            colKey: 'kind',
            title: t('达成条件'),
            width: 240,
            cell: ({ row }) =>
              `${row.kind === 'MECHANIC' ? t('玩过「{{mechanic}}」的作品', { mechanic: row.mechanic ?? t('未选机制') }) : t(BADGE_KIND[row.kind])} ≥ ${thresholdsOf(row).join(' / ')} ${t(KIND_UNIT[row.kind])}`
          },
          { colKey: 'active', title: t('状态'), width: 110, cell: ({ row }) => (row.active ? <Tag theme='success'>{t('在用')}</Tag> : <Tag>{t('停用')}</Tag>) },
          {
            colKey: 'op',
            title: '',
            width: 80,
            cell: ({ row, rowIndex }) => (
              <Button variant='text' onClick={() => setForm({ ...row, index: rowIndex })}>
                {t('编辑')}
              </Button>
            )
          }
        ]}
      />
      <Typography.Text theme='secondary'>
        {t('徽章最多分三级（铜、银、金），达到哪一级的门槛就升到哪一级；只设一级门槛就是单级徽章（主色）。获得后永久保留，级别只升不降；改门槛或停用不会收回。玩过的作品按在桌登记和对局记录统计。')}
      </Typography.Text>
      <Dialog
        visible={!!form}
        width={560}
        header={form && form.index >= 0 ? t('编辑徽章') : t('新建徽章')}
        confirmBtn={{ content: t('保存'), loading: save.isPending }}
        onConfirm={submit}
        onClose={() => setForm(undefined)}
      >
        {form && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Space>
              <Input
                style={{ width: 200 }}
                placeholder={t('编号，如 EXPLORER')}
                maxlength={32}
                disabled={form.index >= 0}
                value={form.code}
                onChange={(v) => setForm({ ...form, code: String(v).toUpperCase() })}
              />
              <Input style={{ width: 200 }} placeholder={t('名称')} maxlength={16} value={form.name} onChange={(v) => setForm({ ...form, name: String(v) })} />
            </Space>
            <Textarea placeholder={t('说明（顾客可见）')} maxlength={60} value={form.description ?? ''} onChange={(v) => setForm({ ...form, description: String(v) })} />
            <Space align='center'>
              <Select
                style={{ width: 180 }}
                value={form.kind}
                onChange={(v) => setForm({ ...form, kind: v as Badge['kind'] })}
                options={Object.entries(BADGE_KIND).map(([value, label]) => ({ value, label: t(label) }))}
              />
              {form.kind === 'MECHANIC' && (
                <Select
                  style={{ width: 130 }}
                  placeholder={t('选择机制')}
                  value={form.mechanic ?? undefined}
                  onChange={(v) => setForm({ ...form, mechanic: v as string })}
                  options={mechanics.map((m) => ({ value: m.name, label: m.name }))}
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
                  <span>{lv > 1 ? t('{{tier}}级门槛（可选）', { tier: t(TIER_NAMES[lv]) }) : t('{{tier}}级门槛', { tier: t(TIER_NAMES[lv]) })}</span>
                  <InputNumber
                    theme='normal'
                    style={{ width: '100%' }}
                    min={lv}
                    max={10000}
                    suffix={t(KIND_UNIT[form.kind])}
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
              {thresholdsOf(form).map((th, i) => (
                <span key={i} className='tier-preview__item'>
                  <TierMedal icon={form.icon} kind={form.kind} tier={i + 1} levels={thresholdsOf(form).length} size={56} />
                  {thresholdsOf(form).length > 1 ? t('{{tier}}级', { tier: t(TIER_NAMES[i + 1]) }) : t('单级')} · {th} {t(KIND_UNIT[form.kind])}
                </span>
              ))}
              <span className='tier-preview__item'>
                <TierMedal icon={form.icon} kind={form.kind} tier={0} levels={thresholdsOf(form).length} size={56} />
                {t('未获得')}
              </span>
            </div>
            <Typography.Text theme='secondary'>{t('图案（不选时按类型用默认图案：{{name}}）', { name: t(BADGE_ART[DEFAULT_ART_BY_KIND[form.kind] ?? 'star'].label) })}</Typography.Text>
            <div className='art-picker'>
              {(Object.keys(BADGE_ART) as BadgeArtName[]).map((name) => (
                <span
                  key={name}
                  className={`art-picker__item${artOf(form.icon, form.kind) === name ? ' is-on' : ''}`}
                  title={t(BADGE_ART[name].hint)}
                  onClick={() => setForm({ ...form, icon: name })}
                >
                  <Medal art={name} size={32} off={artOf(form.icon, form.kind) !== name} />
                  {t(BADGE_ART[name].label)}
                </span>
              ))}
            </div>
            <Checkbox checked={form.active ?? false} onChange={(v) => setForm({ ...form, active: v })}>
              {t('在用（停用后顾客看不到，也不再发放）')}
            </Checkbox>
          </Space>
        )}
      </Dialog>
    </>
  )
}
