import type { Role, User } from './auth'
import { api } from './client'

export type UserWithPassword = User & { temporary_password: string }

export const listUsers = () => api<User[]>('/users')

export const createUser = (body: {
  email: string
  full_name: string
  role: Role
}) => api<UserWithPassword>('/users', { method: 'POST', body })

export const updateUser = (
  id: string,
  body: Partial<Pick<User, 'full_name' | 'role' | 'is_active'>>,
) => api<User>(`/users/${id}`, { method: 'PATCH', body })

export const resetPassword = (id: string) =>
  api<UserWithPassword>(`/users/${id}/reset-password`, { method: 'POST' })
