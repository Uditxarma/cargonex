import type { FscType, PayType, RateType, SideTotal } from '../lib/money'
import type { Status } from '../lib/status'
import { api, qs } from './client'
import type { Page } from './lists'

export type Ref = { id: string; name: string; phone: string | null }
export type Place = { city: string | null; state: string | null }

export type StopIn = {
  stop_type: 'pickup' | 'delivery'
  location_id: string
  date: string | null
  time_from: string | null
  time_to: string | null
  reference_numbers: string | null
  commodity: string | null
  pieces: number | null
  weight_lbs: number | null
  notes: string | null
}

export type Stop = StopIn & {
  id: string
  sequence: number
  location_name: string
  address: string | null
  city: string | null
  state: string | null
  location_notes: string | null
}

export type ChargeIn = {
  side: 'customer' | 'carrier'
  description: string
  amount_cents: number
}

export type Adjustment = {
  id: string
  kind: 'addition' | 'deduction' | 'reimbursement'
  description: string
  amount_cents: number
}

export type LoadIn = {
  customer_id: string
  dispatcher_id: string | null
  customer_ref: string | null
  equipment_type: string | null
  freight_terms: 'prepaid' | 'collect' | 'third_party'
  cust_rate_type: RateType
  cust_rate_cents: number
  cust_pd_cents: number
  cust_fsc_type: FscType
  cust_fsc_value: number
  assignment_type: 'none' | 'driver' | 'carrier'
  driver_id: string | null
  truck_id: string | null
  trailer_id: string | null
  driver_pay_type: PayType | null
  driver_pay_rate: number | null
  driver_miles: number | null
  driver_hours: string | null
  carrier_id: string | null
  carr_rate_type: RateType
  carr_rate_cents: number
  carr_pd_cents: number
  carr_fsc_type: FscType
  carr_fsc_value: number
  loaded_miles: number
  empty_miles: number
  dispatch_notes: string | null
  customer_notes: string | null
  internal_notes: string | null
  stops: StopIn[]
  charges: ChargeIn[]
}

export type LoadMoney = {
  customer: SideTotal
  carrier: SideTotal
  driver_pay_cents: number
  cost_cents: number
  margin_cents: number
  margin_bp: number | null
}

export type Load = Omit<LoadIn, 'stops' | 'charges'> & {
  id: string
  load_number: number | null
  status: Status
  previous_status: Status | null
  version: number
  created_at: string
  updated_at: string
  customer: Ref
  dispatcher: Ref | null
  driver: Ref | null
  truck: Ref | null
  trailer: Ref | null
  carrier: Ref | null
  stops: Stop[]
  charges: (ChargeIn & { id: string })[]
  pay_adjustments: Adjustment[]
  money: LoadMoney
  allowed_moves: Status[]
  invoice_id: string | null
  invoice_number: number | null
  invoice_status: 'open' | 'paid' | 'void' | null
  driver_settlement_id: string | null
  delivered_at: string | null
  completed_at: string | null
  locked_reason: string | null
}

export type LoadEvent = {
  id: string
  created_at: string
  event_type:
    | 'status_change'
    | 'check_call'
    | 'email_sent'
    | 'document_generated'
    | 'note'
  from_status: Status | null
  to_status: Status | null
  city: string | null
  state: string | null
  is_late: boolean
  note: string | null
  user_name: string | null
}

export type LoadRow = {
  id: string
  load_number: number | null
  status: Status
  version: number
  customer: Ref
  customer_ref: string | null
  equipment_type: string | null
  origin: Place | null
  destination: Place | null
  pickup_date: string | null
  delivery_date: string | null
  assignment_type: 'none' | 'driver' | 'carrier'
  driver: Ref | null
  carrier: Ref | null
  truck_unit: string | null
  trailer_unit: string | null
  customer_total_cents: number
  margin_cents: number
  invoice_status: 'open' | 'paid' | 'void' | null
  invoice_number: number | null
  recent_check_calls: LoadEvent[]
  allowed_moves: Status[]
  created_at: string
}

export type LoadFilters = {
  group?: 'board' | 'delivered' | 'all'
  status?: Status[]
  date_field?: 'pickup' | 'delivery'
  from?: string
  to?: string
  customer_id?: string
  driver_id?: string
  carrier_id?: string
  invoice_status?: 'none' | 'open' | 'paid' | 'void'
  q?: string
  sort?: string
  page?: number
  page_size?: number
}

export type AssignmentWarning = { level: 'warning' | 'block'; message: string }

export const listLoads = (filters: LoadFilters) =>
  api<Page<LoadRow>>(`/loads${qs(filters)}`)

export const loadsCsvUrl = (filters: LoadFilters) =>
  `/api/v1/loads/export.csv${qs({ ...filters, page: undefined, page_size: undefined })}`

export const getLoad = (id: string) => api<Load>(`/loads/${id}`)

export const createLoad = (body: LoadIn, pending = false) =>
  api<Load>(`/loads${pending ? '?pending=true' : ''}`, { method: 'POST', body })

export const updateLoad = (id: string, body: LoadIn & { version: number }) =>
  api<Load>(`/loads/${id}`, { method: 'PATCH', body })

export const moveLoad = (id: string, to: Status, version: number) =>
  api<Load>(`/loads/${id}/status`, { method: 'POST', body: { to, version } })

export const duplicateLoad = (id: string) =>
  api<Load>(`/loads/${id}/duplicate`, { method: 'POST' })

export const listEvents = (id: string) =>
  api<LoadEvent[]>(`/loads/${id}/events`)

export const addCheckCall = (
  id: string,
  body: {
    event_type?: 'check_call' | 'note'
    city?: string
    state?: string
    note?: string
    is_late?: boolean
  },
) => api<LoadEvent>(`/loads/${id}/events`, { method: 'POST', body })

export const addAdjustment = (id: string, body: Omit<Adjustment, 'id'>) =>
  api<Adjustment>(`/loads/${id}/pay-adjustments`, { method: 'POST', body })

export const deleteAdjustment = (id: string, adjustmentId: string) =>
  api<void>(`/loads/${id}/pay-adjustments/${adjustmentId}`, {
    method: 'DELETE',
  })

export const assignmentWarnings = (params: {
  driver_id?: string | null
  truck_id?: string | null
  trailer_id?: string | null
  carrier_id?: string | null
  load_id?: string | null
}) => api<AssignmentWarning[]>(`/loads/warnings${qs(params)}`)

/** Loaded miles across the stops in order (Google Distance Matrix; only when a key is set). */
export const calculateMiles = (location_ids: string[]) =>
  api<{ miles: number }>('/loads/miles', {
    method: 'POST',
    body: { location_ids },
  })
