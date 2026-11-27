import { api } from './client'

/** super_admin is the CARGONEX owner; the other roles belong to one client company. */
export type Role = 'super_admin' | 'admin' | 'dispatcher' | 'accounts'
export type CompanyRole = Exclude<Role, 'super_admin'>

export type CompanyBrief = {
  id: string
  name: string
  plan: string
  is_active: boolean
  subscription_ends_on: string | null
  billing_status: string
  /** unpaid: only the admin may sign in, and only to pay on the Billing page */
  access: 'ok' | 'unpaid' | 'suspended'
}

export type User = {
  id: string
  email: string
  full_name: string
  role: Role
  company: CompanyBrief | null // null for the super admin
  is_active: boolean
  must_change_password: boolean
  last_login_at: string | null
  created_at: string
}

export const ROLE_LABEL: Record<Role, string> = {
  super_admin: 'Super Admin',
  admin: 'Admin',
  dispatcher: 'Dispatcher',
  accounts: 'Accounts',
}

export const login = (email: string, password: string) =>
  api<User>('/auth/login', { method: 'POST', body: { email, password } })

export const logout = () => api<void>('/auth/logout', { method: 'POST' })

export const getMe = () => api<User>('/auth/me')

export const changePassword = (
  current_password: string,
  new_password: string,
) =>
  api<User>('/auth/change-password', {
    method: 'POST',
    body: { current_password, new_password },
  })
