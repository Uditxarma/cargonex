import type { CompanyRole, User } from './auth'
import { api } from './client'

export type UserWithPassword = User & { temporary_password: string }

export const listUsers = () => api<User[]>('/users')

export const createUser = (body: {
  email: string
  full_name: string
  role: CompanyRole
}) => api<UserWithPassword>('/users', { method: 'POST', body })

export const updateUser = (
  id: string,
  body: { full_name?: string; role?: CompanyRole; is_active?: boolean },
) => api<User>(`/users/${id}`, { method: 'PATCH', body })

export const resetPassword = (id: string) =>
  api<UserWithPassword>(`/users/${id}/reset-password`, { method: 'POST' })
