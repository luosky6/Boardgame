import { useMemo, useState, type ReactNode } from 'react'
import { Card } from 'tdesign-react'
import { useCrumb } from '../../crumb'
import { N_, useT } from '../../i18n'
import { Coupons } from './Coupons'
import { DictRules } from './Dicts'
import { Holidays } from './Holidays'
import { LimitRules } from './Limits'
import { MembershipProducts } from './Members'
import { OperationRules } from './Operations'
import { PricingVersions } from './Pricing'
import { PointsRules } from './Points'
import { Products } from './Products'
import { Promotions } from './Promotions'
import { InspectionRules } from './Inspections'
import { RentalRules } from './Rentals'
import { SchoolRules } from './School'
import { ShowcaseRules } from './Showcase'
import { AssistantRules } from './Assistant'
import { ReservationRules } from './Reservations'
import { Vouchers } from './Vouchers'
import { WalletRules } from './WalletRules'
import { SlotContext } from './slots'
import './rules.css'

/** M-06 规则配置中心：价格版本、节假日（S5a）；会员产品、储值与会员规则（S5b）；商品、团购券（S5c）；预约与拼团（S7a、S7b）；租借（S12b）；运营（S8a）；自动优惠、优惠券（S10a）；桌游库首页展示（S16）；积分与徽章（S18）；桌游助手（S24a）；密码长度、点单数量、报表范围（S23）；数据字典（S28c）。 */
const SECTIONS: { value: string; label: string; el: ReactNode }[] = [
  { value: 'pricing', label: N_('价格版本'), el: <PricingVersions /> },
  { value: 'holidays', label: N_('节假日日历'), el: <Holidays /> },
  { value: 'promotions', label: N_('促销'), el: <Promotions /> },
  { value: 'coupons', label: N_('优惠券'), el: <Coupons /> },
  { value: 'members', label: N_('会员产品与权益'), el: <MembershipProducts /> },
  { value: 'wallet', label: N_('储值与会员规则'), el: <WalletRules /> },
  { value: 'points', label: N_('积分与徽章'), el: <PointsRules /> },
  { value: 'products', label: N_('商品与分类'), el: <Products /> },
  { value: 'vouchers', label: N_('团购券类型'), el: <Vouchers /> },
  { value: 'school', label: N_('校历'), el: <SchoolRules /> },
  { value: 'reservations', label: N_('预约与拼团'), el: <ReservationRules /> },
  { value: 'rentals', label: N_('租借'), el: <RentalRules /> },
  { value: 'showcase', label: N_('桌游库'), el: <ShowcaseRules /> },
  { value: 'assistant', label: N_('桌游助手'), el: <AssistantRules /> },
  { value: 'inspections', label: N_('配件检查'), el: <InspectionRules /> },
  { value: 'operations', label: N_('各类阈值'), el: <OperationRules /> },
  { value: 'limits', label: N_('密码与点单上限'), el: <LimitRules /> },
  { value: 'dicts', label: N_('数据字典'), el: <DictRules /> }
]

export function RulesPage() {
  const { t } = useT()
  const [tab, setTab] = useState('pricing')
  // 挂载点用稳定的 setter 当 ref（内联箭头函数每次渲染都是新 ref，会无限重渲染）
  const [actionsEl, setActionsEl] = useState<HTMLElement | null>(null)
  const [asideEl, setAsideEl] = useState<HTMLElement | null>(null)
  const slots = useMemo(() => ({ actions: actionsEl, aside: asideEl }), [actionsEl, asideEl])
  const cur = SECTIONS.find((x) => x.value === tab) ?? SECTIONS[0]
  useCrumb(t(cur.label))
  // 定稿 M-06：左边白色分类卡（选中项浅主色底），右边是分类内容；版本按生效时间发布的说明放在内容上方
  return (
    <Card title={t('规则配置中心')} className='m06' actions={<span ref={setActionsEl} />}>
     <SlotContext.Provider value={slots}>
      <div className='m06-layout'>
        <nav className='m06-nav'>
          {SECTIONS.map((x) => (
            <span key={x.value} className={`m06-nav__item${x.value === tab ? ' is-on' : ''}`} onClick={() => setTab(x.value)}>
              {t(x.label)}
            </span>
          ))}
        </nav>
        <div className='m06-main'>
          {/* 数据字典不按版本发布，说明写在它自己的页面里 */}
          {tab !== 'dicts' && <p className='m06-intro'>
            {tab === 'pricing'
              ? t('规则按版本发布：改价格先建草稿，设好生效时间再发布；已经开始计时的玩家仍按开始时的版本结账。')
              : t('规则按版本发布：新版本从生效时间起用于新的计费和核销；已经开始计时的玩家仍按开始时的版本结账。')}
          </p>}
          <div className='m06-panel'>{cur.el}</div>
        </div>
        <div className='m06-aside' ref={setAsideEl} />
      </div>
     </SlotContext.Provider>
    </Card>
  )
}
