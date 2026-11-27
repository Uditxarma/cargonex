// Subscriptions through Stripe: AED 350 per company per month.
import { api } from './client'

export type Billing = {
  access: 'ok' | 'unpaid' | 'suspended'
  billing_status: 'manual' | 'pending' | 'active' | 'past_due' | 'canceled'
  plan: string
  paid_through: string | null
  price_fils: number
  price_label: string
  online_payment: boolean
  can_manage: boolean
}

export const signup = (body: {
  company_name: string
  admin_name: string
  email: string
  password: string
  phone?: string
}) => api<{ url: string }>('/public/signup', { method: 'POST', body })

export const signupStatus = (sessionId: string) =>
  api<{ paid: boolean; company_name: string | null }>(
    `/public/signup/status?session_id=${encodeURIComponent(sessionId)}`,
  )

export const getBilling = () => api<Billing>('/billing')

/** After Stripe Checkout sends the admin back to /billing?session_id=… */
export const applyCheckout = (sessionId: string) =>
  api<Billing>(`/billing/return?session_id=${encodeURIComponent(sessionId)}`)

export const startCheckout = () =>
  api<{ url: string }>('/billing/checkout', { method: 'POST' })

export const openPortal = () =>
  api<{ url: string }>('/billing/portal', { method: 'POST' })
