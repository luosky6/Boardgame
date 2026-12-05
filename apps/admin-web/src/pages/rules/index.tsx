import { Card, Tabs } from 'tdesign-react'
import { Holidays } from './Holidays'
import { PricingVersions } from './Pricing'

/** M-06 规则配置中心（S5a 部分）：价格版本、节假日。促销、优惠券、会员产品等在后续切片加入。 */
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
      </Tabs>
    </Card>
  )
}
