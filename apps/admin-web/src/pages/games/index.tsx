import { CrumbTabs } from '../../components/CrumbTabs'
import { Card, Tabs } from 'tdesign-react'
import { useT } from '../../i18n'
import { Copies } from './Copies'
import { ImportPanel } from './Import'
import { Titles } from './Titles'
import { Vocabulary } from './Vocabulary'

/** M-05 桌游（GAM-01~04、GAM-07）：作品与版本、库存与标签、词表、批量导入 */
export function GamesPage() {
  const { t } = useT()
  return (
    <Card title={t('桌游')}>
      <CrumbTabs defaultValue='titles'>
        <Tabs.TabPanel value='titles' label={t('作品')}>
          <Titles />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='copies' label={t('库存')}>
          <Copies />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='vocabulary' label={t('词表')}>
          <Vocabulary />
        </Tabs.TabPanel>
        <Tabs.TabPanel value='import' label={t('批量导入')}>
          <ImportPanel />
        </Tabs.TabPanel>
      </CrumbTabs>
    </Card>
  )
}
