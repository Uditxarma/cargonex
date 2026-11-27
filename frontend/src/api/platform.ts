// Super admin only: client companies (subscriptions) and every user.
import type { User } from './auth'
import { api, qs } from './client'
import type { UserWithPassword } from './users'

/** standard = the paid plan (AED 350/month); trial = set up by hand, free until its date */
export type Plan = 'trial' | 'standard'
export const PLANS: Plan[] = ['trial', 'standard']

export type Company = {
  id: string
  name: string
  is_active: boolean
  plan: Plan
  subscription_ends_on: string | null
  max_users: number | null
  platform_notes: string | null
  phone: string | null
  email: string | null
  city: string | null
  country: string
  status: 'active' | 'unpaid' | 'suspended'
  billing_status: 'manual' | 'pending' | 'active' | 'past_due' | 'canceled'
  stripe_customer_id: string | null
  stripe_subscription_id: string | null
  active_users: number
  load_count: number
  open_invoices_cents: number
}

export type SubscriptionIn = {
  name?: string
  is_active?: boolean
  plan?: Plan
  subscription_ends_on?: string | null
  max_users?: number | null
  platform_notes?: string | null
}

export const listCompanies = () => api<Company[]>('/platform/companies')

export const createCompany = (
  body: SubscriptionIn & {
    name: string
    admin_email: string
    admin_name: string
  },
) =>
  api<{ company: Company; admin: UserWithPassword }>('/platform/companies', {
    method: 'POST',
    body,
  })

export const updateCompany = (id: string, body: SubscriptionIn) =>
  api<Company>(`/platform/companies/${id}`, { method: 'PATCH', body })

export type PlatformUser = User & { company_name: string | null }

export const listAllUsers = (params: { company_id?: string; q?: string }) =>
  api<PlatformUser[]>(`/platform/users${qs(params)}`)

export const setUserActive = (id: string, is_active: boolean) =>
  api<PlatformUser>(`/platform/users/${id}`, {
    method: 'PATCH',
    body: { is_active },
  })

export const resetAnyPassword = (id: string) =>
  api<UserWithPassword>(`/platform/users/${id}/reset-password`, {
    method: 'POST',
  })
