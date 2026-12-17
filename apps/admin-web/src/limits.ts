import { useQuery } from '@tanstack/react-query'
import { api, unwrap } from './api'

/**
 * 店长可配置的规则数字（S23）：后台各页从接口读取，不在前端写死。
 * 读不到（加载中、无权限）时返回 undefined：页面不显示数字，也不做前端限制，由后端校验为准。
 */
const STALE = 60_000

/** 员工密码最少字符数（免登录接口，改密页、员工页共用） */
export function usePasswordMinLength(): number | undefined {
  const { data } = useQuery({
    queryKey: ['iam-password-policy'],
    queryFn: () => unwrap(api.GET('/api/v1/iam/password-policy')),
    staleTime: STALE
  })
  return data?.min_length
}

/** 营业报表、总览、运营分析、渠道报表的最长日期范围（txn.settings.report_max_days） */
export function useReportMaxDays(): number | undefined {
  const { data } = useQuery({ queryKey: ['txn-settings'], queryFn: () => unwrap(api.GET('/api/v1/txn/settings')), staleTime: STALE })
  return data?.report_max_days
}

/** 导出、数据质量、预测的最长日期范围（dat.settings.range_max_days） */
export function useDatRangeMaxDays(): number | undefined {
  const { data } = useQuery({ queryKey: ['dat-settings'], queryFn: () => unwrap(api.GET('/api/v1/dat/settings')), staleTime: STALE })
  return data?.range_max_days
}

/** 外部因素报表、天气列表的最长日期范围（dat.settings.external_report_max_days） */
export function useExternalMaxDays(): number | undefined {
  const { data } = useQuery({ queryKey: ['dat-settings'], queryFn: () => unwrap(api.GET('/api/v1/dat/settings')), staleTime: STALE })
  return data?.external_report_max_days
}

/** 工作记录的最长日期范围（ops.settings.work_report_max_days） */
export function useWorkMaxDays(): number | undefined {
  const { data } = useQuery({ queryKey: ['ops-settings'], queryFn: () => unwrap(api.GET('/api/v1/ops/settings')), staleTime: STALE })
  return data?.work_report_max_days
}

/** 渠道码在顾客手机本机保留的天数（dat.settings.channel_keep_days） */
export function useChannelKeepDays(): number | undefined {
  const { data } = useQuery({ queryKey: ['dat-settings'], queryFn: () => unwrap(api.GET('/api/v1/dat/settings')), staleTime: STALE })
  return data?.channel_keep_days
}

export { clampRange, spanDays } from './rangeLimit'
