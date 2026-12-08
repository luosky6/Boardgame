import { Card, Tabs } from 'tdesign-react'
import { Coupons } from './Coupons'
import { Holidays } from './Holidays'
import { MembershipProducts } from './Members'
import { OperationRules } from './Operations'
import { PricingVersions } from './Pricing'
import { Products } from './Products'
import { Promotions } from './Promotions'
import { InspectionRules } from './Inspections'
import { RentalRules } from './Rentals'
import { SchoolRules } from './School'
import { ShowcaseRules } from './Showcase'
import { ReservationRules } from './Reservations'
import { Vouchers } from './Vouchers'
import { WalletRules } from './WalletRules'
import './rules.css'

/** M-06 规则配置中心：价格版本、节假日（S5a）；会员产品、储值与会员规则（S5b）；商品、团购券（S5c）；预约与拼团（S7a、S7b）；租借（S12b）；运营（S8a）；自动优惠、优惠券（S10a）；桌游库首页展示（S16）。 */
export function RulesPage() {
  return (
    <Card title='M-06 规则配置中心' className='m06'>
      <p className='m06-intro'>
        规则按版本生效：新版本从生效时间起用于新的计费和核销；已经开始计时的玩家仍按开始时的版本结账。
      </p>
      <Tabs defaultValue='pricing' placement='left' className='m06-tabs'>
        <Tabs.TabPanel value='pricing' label='价格版本'>
          <PricingVersions />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='holidays' label='节假日'>
          <Holidays />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='promotions' label='自动优惠'>
          <Promotions />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='coupons' label='优惠券'>
          <Coupons />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='members' label='会员产品'>
          <MembershipProducts />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='wallet' label='储值与会员规则'>
          <WalletRules />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='products' label='商品'>
          <Products />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='vouchers' label='团购券'>
          <Vouchers />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='school' label='校历'>
          <SchoolRules />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='reservations' label='预约与拼团'>
          <ReservationRules />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='rentals' label='租借'>
          <RentalRules />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='showcase' label='桌游库'>
          <ShowcaseRules />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='inspections' label='配件检查'>
          <InspectionRules />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='operations' label='运营'>
          <OperationRules />
        </Tabs.TabPanel>
      </Tabs>
    </Card>
  )
}
