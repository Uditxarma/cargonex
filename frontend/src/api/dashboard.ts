import { api, qs } from './client'

export type Week = {
  week_start: string
  revenue_cents: number
  margin_cents: number
}

export type AttentionItem = {
  kind: 'check_call' | 'expiry'
  name: string
  what: string
  when?: string
  expired?: boolean
  load_id?: string
  list?: string
  id?: string
}

/** Money keys are absent for Dispatchers: the backend leaves them out. */
export type Dashboard = {
  period_from: string
  period_to: string
  open_loads: number
  delivered_count: number
  delivered_not_invoiced_count: number
  attention: AttentionItem[]
  revenue_cents?: number
  margin_cents?: number
  margin_bp?: number | null
  delivered_not_invoiced_cents?: number
  unpaid_invoices_cents?: number
  weekly?: Week[]
}

export const getDashboard = (from: string, to: string) =>
  api<Dashboard>(`/dashboard${qs({ from, to })}`)
