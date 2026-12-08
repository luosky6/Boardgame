import { Children, isValidElement, useState, type ReactElement, type ReactNode } from 'react'
import { Tabs } from 'tdesign-react'
import { useCrumb } from '../crumb'

interface PanelProps {
  value: string
  label: ReactNode
}

/** 页面级页签：和 TDesign Tabs 用法一样，当前页签名同步到顶栏面包屑第二级（定稿「门店 / 地图编辑器」） */
export function CrumbTabs({ defaultValue, children }: { defaultValue: string; children: ReactNode }) {
  const [value, setValue] = useState(defaultValue)
  const panels = Children.toArray(children).filter(isValidElement) as ReactElement<PanelProps>[]
  const label = panels.find((p) => p.props.value === value)?.props.label
  useCrumb(typeof label === 'string' ? label : undefined)
  return (
    <Tabs value={value} onChange={(v) => setValue(String(v))}>
      {children}
    </Tabs>
  )
}
