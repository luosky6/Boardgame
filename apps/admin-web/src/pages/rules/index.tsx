import { Card, Tabs } from 'tdesign-react'
import { Holidays } from './Holidays'
import { MembershipProducts } from './Members'
import { OperationRules } from './Operations'
import { PricingVersions } from './Pricing'
import { Products } from './Products'
import { ReservationRules } from './Reservations'
import { Vouchers } from './Vouchers'
import { WalletRules } from './WalletRules'

/** M-06 规则配置中心：价格版本、节假日（S5a）；会员产品、储值与会员规则（S5b）；商品、团购券（S5c）；预约与拼团（S7a、S7b）；运营（S8a）。 */
export function RulesPage() {
  return (
    <Card title='M-06 规则配置中心'>
      <Tabs defaultValue='pricing'>
        <Tabs.TabPanel value='pricing' label='价格版本'>
          <PricingVersions />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='holidays' label='节假日'>
          <Holidays />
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
        <Tabs.TabPanel value='reservations' label='预约与拼团'>
          <ReservationRules />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='operations' label='运营'>
          <OperationRules />
        </Tabs.TabPanel>
      </Tabs>
    </Card>
  )
}
