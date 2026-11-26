import type { PayType } from '../lib/money'
import { api, qs } from './client'

export type Page<T> = { items: T[]; total: number }

type Base = {
  id: string
  created_at: string
  updated_at: string
  is_active: boolean
}
type Address = {
  address1: string | null
  address2: string | null
  city: string | null
  state: string | null
  postal_code: string | null
  country: string
}

export type Customer = Base &
  Address & {
    name: string
    contact_name: string | null
    phone: string | null
    email: string | null
    payment_terms_days: number
    credit_limit_cents: number | null
    notes: string | null
  }

export type Location = Base &
  Address & {
    name: string
    contact_name: string | null
    phone: string | null
    hours: string | null
    appointment_required: boolean
    notes: string | null
  }

export type Driver = Base & {
  name: string
  first_name: string
  last_name: string
  phone: string | null
  email: string | null
  default_pay_type: PayType
  default_pay_rate: number
  cdl_number: string | null
  cdl_expiry: string | null
  medical_card_expiry: string | null
  drug_test_date: string | null
}

export type Truck = Base & {
  unit_number: string
  make: string | null
  model: string | null
  year: number | null
  vin: string | null
  plate: string | null
  plate_state: string | null
  plate_expiry: string | null
  inspection_expiry: string | null
  insurance_expiry: string | null
}

export type Trailer = Base & {
  unit_number: string
  trailer_type: string | null
  plate: string | null
  plate_expiry: string | null
  inspection_expiry: string | null
}

export type Carrier = Base &
  Address & {
    name: string
    contact_name: string | null
    phone: string | null
    email: string | null
    mc_number: string | null
    dot_number: string | null
    tax_id: string | null
    payment_terms_days: number
    insurance_provider: string | null
    insurance_expiry: string | null
  }

export type ListName =
  'customers' | 'locations' | 'drivers' | 'trucks' | 'trailers' | 'carriers'

export type ListRow = {
  customers: Customer
  locations: Location
  drivers: Driver
  trucks: Truck
  trailers: Trailer
  carriers: Carrier
}

export type ListQuery = {
  q?: string
  active?: boolean
  page?: number
  page_size?: number
}

export const listItems = <L extends ListName>(list: L, query: ListQuery = {}) =>
  api<Page<ListRow[L]>>(`/${list}${qs(query)}`)

export const getItem = <L extends ListName>(list: L, id: string) =>
  api<ListRow[L]>(`/${list}/${id}`)

export const createItem = <L extends ListName>(
  list: L,
  body: Record<string, unknown>,
) => api<ListRow[L]>(`/${list}`, { method: 'POST', body })

export const updateItem = <L extends ListName>(
  list: L,
  id: string,
  body: Record<string, unknown>,
) => api<ListRow[L]>(`/${list}/${id}`, { method: 'PATCH', body })

export type ImportResult = {
  imported: number
  rejected: number
  errors: { row: number; message: string }[]
}

export function importCsv(list: ListName, file: File) {
  const form = new FormData()
  form.append('file', file)
  return api<ImportResult>(`/${list}/import`, { method: 'POST', body: form })
}

export type RecurringItem = {
  id: string
  driver_id: string
  kind: 'addition' | 'deduction'
  description: string
  amount_cents: number
  is_active: boolean
}

export const listRecurring = (driverId: string) =>
  api<RecurringItem[]>(`/drivers/${driverId}/recurring-items`)

export const addRecurring = (
  driverId: string,
  body: Omit<RecurringItem, 'id' | 'driver_id'>,
) =>
  api<RecurringItem>(`/drivers/${driverId}/recurring-items`, {
    method: 'POST',
    body,
  })

export const updateRecurring = (
  driverId: string,
  id: string,
  body: Omit<RecurringItem, 'id' | 'driver_id'>,
) =>
  api<RecurringItem>(`/drivers/${driverId}/recurring-items/${id}`, {
    method: 'PATCH',
    body,
  })
