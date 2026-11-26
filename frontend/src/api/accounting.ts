import { api, apiUrl, qs } from './client'
import type { Adjustment, Ref } from './loads'

export type ReceivablesTab = 'delivered' | 'completed' | 'invoiced' | 'paid'

export type ReceivableRow = {
  load_id: string
  load_number: number | null
  version: number
  status: 'delivered' | 'completed'
  customer: Ref
  customer_ref: string | null
  origin: string | null
  destination: string | null
  delivery_date: string | null
  total_cents: number
  invoice_id: string | null
  invoice_number: number | null
  invoice_date: string | null
  due_date: string | null
  invoice_status: 'open' | 'paid' | 'void' | null
  paid_at: string | null
  days_outstanding: number | null
}

export type Invoice = {
  id: string
  invoice_number: number
  customer: Ref
  invoice_date: string
  due_date: string
  status: 'open' | 'paid' | 'void'
  total_cents: number
  paid_at: string | null
  load_ids: string[]
}

export const getReceivables = (tab: ReceivablesTab, q?: string) =>
  api<ReceivableRow[]>(`/accounting/receivables${qs({ tab, q })}`)

export const createInvoice = (loadIds: string[]) =>
  api<Invoice>('/invoices', { method: 'POST', body: { load_ids: loadIds } })

export const voidInvoice = (id: string) =>
  api<Invoice>(`/invoices/${id}/void`, { method: 'POST' })

export const markInvoicePaid = (id: string) =>
  api<Invoice>(`/invoices/${id}/paid`, { method: 'POST' })

export const markInvoiceUnpaid = (id: string) =>
  api<Invoice>(`/invoices/${id}/unpaid`, { method: 'POST' })

export const invoicePdfUrl = (id: string) => apiUrl(`/invoices/${id}.pdf`)

// ---- Driver pay ---------------------------------------------------------------

export type DriverPayRow = {
  load_id: string
  load_number: number | null
  status: string
  delivery_date: string | null
  origin: string | null
  destination: string | null
  pay_basis: string
  standard_pay_cents: number
  adjustments: Adjustment[]
  total_cents: number
}

export type SettlementSummary = {
  id: string
  created_at: string
  period_start: string
  period_end: string
  status: 'generated' | 'reversed'
  total_cents: number
  load_count: number
}

export type DriverPayReport = {
  driver: Ref
  loads: DriverPayRow[]
  recurring_items: {
    id: string
    kind: 'addition' | 'deduction'
    description: string
    amount_cents: number
  }[]
  settlements: SettlementSummary[]
}

export type SettlementBody = {
  driver_id: string
  period_start: string
  period_end: string
  load_ids: string[]
  include_recurring: boolean
}

export type SettlementLine = {
  kind: string
  description: string
  amount_cents: number
  load_id: string | null
}

export type SettlementPreview = {
  driver: Ref
  period_start: string
  period_end: string
  lines: SettlementLine[]
  total_cents: number
}

export type Settlement = SettlementPreview & {
  id: string
  status: 'generated' | 'reversed'
  created_at: string
}

export const getDriverPay = (driverId: string, from: string, to: string) =>
  api<DriverPayReport>(
    `/accounting/driver-pay${qs({ driver_id: driverId, from, to })}`,
  )

export const previewSettlement = (body: SettlementBody) =>
  api<SettlementPreview>('/settlements/preview', { method: 'POST', body })

export const generateSettlement = (body: SettlementBody) =>
  api<Settlement>('/settlements', { method: 'POST', body })

export const reverseSettlement = (id: string) =>
  api<Settlement>(`/settlements/${id}/reverse`, { method: 'POST' })

export const settlementPdfUrl = (id: string) => apiUrl(`/settlements/${id}.pdf`)

// ---- Carrier pay --------------------------------------------------------------

export type CarrierTab = 'unbilled' | 'received' | 'paid'

export type CarrierBill = {
  id: string
  carrier_invoice_number: string
  received_date: string
  amount_cents: number
  status: 'received' | 'paid'
  paid_at: string | null
  paid_reference: string | null
}

export type CarrierPayRow = {
  load_id: string
  load_number: number | null
  status: string
  carrier: Ref
  delivery_date: string | null
  origin: string | null
  destination: string | null
  agreed_cents: number
  bill: CarrierBill | null
  aging_days: number | null
}

export const getCarrierPay = (tab: CarrierTab) =>
  api<CarrierPayRow[]>(`/accounting/carrier-pay${qs({ tab })}`)

export const receiveBill = (body: {
  load_id: string
  carrier_invoice_number: string
  received_date: string
  amount_cents: number
}) =>
  api<CarrierBill & { warning: string | null }>('/carrier-bills', {
    method: 'POST',
    body,
  })

export const payBills = (billIds: string[], paidReference: string) =>
  api<CarrierBill[]>('/carrier-bills/pay', {
    method: 'POST',
    body: { bill_ids: billIds, paid_reference: paidReference },
  })

export const unpayBill = (id: string) =>
  api<CarrierBill>(`/carrier-bills/${id}/unpay`, { method: 'POST' })

export const paymentsPdfUrl = (billIds: string[]) =>
  apiUrl(`/carrier-bills/payments.pdf${qs({ ids: billIds })}`)
