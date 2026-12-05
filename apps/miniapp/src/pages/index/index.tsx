import { View } from '@tarojs/components'
import { useEffect } from 'react'
import { nav } from '@/adapters'
import { getMode, homeOf } from '@/services/mode'

/** 启动页：按上次的模式进入顾客首页或店员工作台（IA §1）。 */
export default function Entry() {
  useEffect(() => {
    nav.reLaunch(homeOf(getMode()))
  }, [])
  return <View className='page' />
}
