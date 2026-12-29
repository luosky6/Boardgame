import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type MemberPanel = components['schemas']['MemberPanel']
export type Membership = components['schemas']['MembershipOut']
export type Product = components['schemas']['ProductOut']
export type WalletSettings = components['schemas']['WalletSettings']
export type Ledger = components['schemas']['LedgerOut']
export type StudentStatus = components['schemas']['StudentStatus']
export type PointsSummary = components['schemas']['PointsSummary']
export type PointsLedger = components['schemas']['PointsLedgerOut']
export type Reward = components['schemas']['RewardOut']
export type Redemption = components['schemas']['RedemptionOut']
export type StaffRedemption = components['schemas']['StaffRedemptionOut']
export type Badge = components['schemas']['BadgeOut']

const API = '/api/v1/mbr'

export const mbr = {
  // 顾客
  products: () => call<Product[]>(`${API}/products`),
  walletSettings: () => call<WalletSettings>(`${API}/wallet-settings`),
  me: () => call<MemberPanel>(`${API}/me`),
  myLedger: (before?: string) =>
    call<Ledger[]>(`${API}/me/ledger${before ? `?before=${encodeURIComponent(before)}` : ''}`),
  // 积分与徽章（S18）
  points: () => call<PointsSummary>(`${API}/me/points`),
  pointsLedger: () => call<PointsLedger[]>(`${API}/me/points/ledger`),
  rewards: () => call<Reward[]>(`${API}/points/rewards`),
  redeem: (rewardId: string, idempotencyKey: string) =>
    call<Redemption>(`${API}/me/points/redeem`, { method: 'POST', body: { reward_id: rewardId }, idempotencyKey }),
  redemptions: () => call<Redemption[]>(`${API}/me/points/redemptions`),
  cancelRedemption: (id: string) => call<Redemption>(`${API}/me/points/redemptions/${id}/cancel`, { method: 'POST' }),
  badges: () => call<Badge[]>(`${API}/me/badges`),
  // 店员
  redemptionByCode: (code: string) => call<StaffRedemption>(`${API}/points/redemptions/by-code/${encodeURIComponent(code)}`),
  useRedemption: (id: string) => call<StaffRedemption>(`${API}/points/redemptions/${id}/use`, { method: 'POST' }),
  lookup: (text: string) => call<MemberPanel>(`${API}/customers/lookup`, { method: 'POST', body: { text } }),
  verifyStudent: (userId: string, validTo: string) =>
    call<StudentStatus>(`${API}/students/verify`, { method: 'POST', body: { user_id: userId, valid_to: validTo } }),
  revokeStudent: (id: string, reason: string) =>
    call<StudentStatus>(`${API}/students/${id}/revoke`, { method: 'POST', body: { reason } })
}
