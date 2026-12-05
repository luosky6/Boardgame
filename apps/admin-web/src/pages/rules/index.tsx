import { Card, Tabs } from 'tdesign-react'
import { Holidays } from './Holidays'
import { MembershipProducts } from './Members'
import { PricingVersions } from './Pricing'
import { WalletRules } from './WalletRules'

/** M-06 规则配置中心：价格版本、节假日（S5a）；会员产品、储值与会员规则（S5b）。促销、优惠券、商品等在后续切片加入。 */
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
      </Tabs>
    </Card>
  )
}
