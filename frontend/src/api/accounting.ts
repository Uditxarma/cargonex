// The Accounts portal: loads the dispatchers sent for invoicing, and their invoices.
import { api, apiUrl, qs } from './client'
import type { Ref } from './loads'

/** to_invoice: waiting to be invoiced; not_sent / sent: open invoices; paid. */
export type AccountsTab = 'to_invoice' | 'not_sent' | 'sent' | 'paid'

export type AccountsRow = {
  load_id: string
  load_number: number | null
  version: number
  status: 'to_invoice' | 'invoiced'
  customer: Ref
  customer_ref: string | null
  dispatcher_name: string | null
  origin: string | null
  destination: string | null
  delivery_date: string | null
  sent_to_accounts_at: string | null
  total_cents: number
  invoice_id: string | null
  invoice_number: number | null
  invoice_date: string | null
  due_date: string | null
  invoice_status: 'open' | 'paid' | 'void' | null
  invoice_sent_at: string | null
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
  sent_at: string | null
  paid_at: string | null
  load_ids: string[]
}

export type TabCount = { count: number; total_cents: number }

export const getAccountsLoads = (tab: AccountsTab, q?: string) =>
  api<AccountsRow[]>(`/accounting/loads${qs({ tab, q })}`)

export const getAccountsSummary = () =>
  api<Record<AccountsTab, TabCount>>('/accounting/summary')

export const createInvoice = (loadIds: string[]) =>
  api<Invoice>('/invoices', { method: 'POST', body: { load_ids: loadIds } })

export const voidInvoice = (id: string) =>
  api<Invoice>(`/invoices/${id}/void`, { method: 'POST' })

export type InvoiceAction = 'sent' | 'unsent' | 'paid' | 'unpaid'

export const markInvoice = (id: string, action: InvoiceAction) =>
  api<Invoice>(`/invoices/${id}/${action}`, { method: 'POST' })

/** Email the invoice PDF to the customer; marks it sent. */
export const emailInvoice = (
  id: string,
  body: { to: string[]; cc?: string[]; message?: string },
) =>
  api<{ sent: boolean; detail: string; invoice: Invoice }>(
    `/invoices/${id}/email`,
    { method: 'POST', body },
  )

export const invoicePdfUrl = (id: string) => apiUrl(`/invoices/${id}.pdf`)
