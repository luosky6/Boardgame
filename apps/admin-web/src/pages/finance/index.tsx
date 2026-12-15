import { CrumbTabs } from '../../components/CrumbTabs'
import { Card, Tabs } from 'tdesign-react'
import { useT } from '../../i18n'
import { Payments, Refunds } from './Lists'
import { Orders } from './Orders'
import { Reconciliations } from './Recon'
import { DailyReportPage } from './Report'

/** M-08 财务：订单（S5a~S5c）；支付、退款、对账、收入日报（S5d）。 */
export function FinancePage() {
  const { t } = useT()
  return (
    <Card title={t('财务')}>
      <CrumbTabs defaultValue='orders'>
        <Tabs.TabPanel value='orders' label={t('订单')}>
          <Orders />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='payments' label={t('支付')}>
          <Payments />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='refunds' label={t('退款')}>
          <Refunds />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='recon' label={t('对账')}>
          <Reconciliations />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='report' label={t('收入日报')}>
          <DailyReportPage />
        </Tabs.TabPanel>
      </CrumbTabs>
    </Card>
  )
}
