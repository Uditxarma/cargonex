import { api, qs } from './client'

export type CompanySettings = {
  name: string
  // Subscription: read-only here, changed by CARGONEX (the super admin)
  plan: string
  subscription_ends_on: string | null
  max_users: number | null
  address1: string | null
  address2: string | null
  city: string | null
  state: string | null
  postal_code: string | null
  country: string
  phone: string | null
  email: string | null
  mc_number: string | null
  dot_number: string | null
  has_logo: boolean
  currency: string
  next_load_number: number
  next_invoice_number: number
  invoice_date_mode: 'creation' | 'delivery'
  require_carrier_insurance: boolean
  ratecon_note: string | null
  driver_sheet_note: string | null
  bol_note: string | null
  invoice_note: string | null
  maps_enabled: boolean
}

export const getSettings = () => api<CompanySettings>('/settings')

export const updateSettings = (body: Partial<CompanySettings>) =>
  api<CompanySettings>('/settings', { method: 'PATCH', body })

export function uploadLogo(file: File) {
  const form = new FormData()
  form.append('file', file)
  return api<CompanySettings>('/settings/logo', { method: 'POST', body: form })
}

export type AuditEntry = {
  id: string
  created_at: string
  user_name: string | null
  action: string
  entity_type: string
  entity_id: string | null
  details: Record<string, unknown> | null
  ip_address: string | null
}

export const getAuditLog = (params: {
  action?: string
  date_from?: string
  date_to?: string
  page?: number
  page_size?: number
}) => api<{ items: AuditEntry[]; total: number }>(`/audit-log${qs(params)}`)
