import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type MemberPanel = components['schemas']['MemberPanel']
export type Membership = components['schemas']['MembershipOut']
export type Product = components['schemas']['ProductOut']
export type WalletSettings = components['schemas']['WalletSettings']
export type Ledger = components['schemas']['LedgerOut']
export type StudentStatus = components['schemas']['StudentStatus']

const API = '/api/v1/mbr'

export const mbr = {
  // 顾客
  products: () => call<Product[]>(`${API}/products`),
  walletSettings: () => call<WalletSettings>(`${API}/wallet-settings`),
  me: () => call<MemberPanel>(`${API}/me`),
  myLedger: (before?: string) =>
    call<Ledger[]>(`${API}/me/ledger${before ? `?before=${encodeURIComponent(before)}` : ''}`),
  // 店员
  lookup: (text: string) => call<MemberPanel>(`${API}/customers/lookup`, { method: 'POST', body: { text } }),
  verifyStudent: (userId: string, validTo: string) =>
    call<StudentStatus>(`${API}/students/verify`, { method: 'POST', body: { user_id: userId, valid_to: validTo } }),
  revokeStudent: (id: string, reason: string) =>
    call<StudentStatus>(`${API}/students/${id}/revoke`, { method: 'POST', body: { reason } })
}
