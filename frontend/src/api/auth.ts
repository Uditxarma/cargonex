import { api } from './client'

export type Role = 'admin' | 'dispatcher' | 'accounting'

export type User = {
  id: string
  email: string
  full_name: string
  role: Role
  is_active: boolean
  must_change_password: boolean
  last_login_at: string | null
  created_at: string
}

export const ROLE_LABEL: Record<Role, string> = {
  admin: 'Admin',
  dispatcher: 'Dispatcher',
  accounting: 'Accounting',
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
