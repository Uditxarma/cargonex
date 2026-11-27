import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileText, Mail, Search, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  type AccountsRow,
  type AccountsTab,
  createInvoice,
  emailInvoice,
  getAccountsLoads,
  getAccountsSummary,
  type InvoiceAction,
  invoicePdfUrl,
  markInvoice,
  voidInvoice,
} from '../../api/accounting'
import { reopenLoad } from '../../api/loads'
import { PageHeader, QueryState, TabButtons, Table } from '../../components/ui'
import { fmtDate, fmtShort, today } from '../../lib/dates'
import { money } from '../../lib/money'
import { toast } from '../../lib/toast'

const TABS: { value: AccountsTab; label: string; empty: string }[] = [
  {
    value: 'to_invoice',
    label: 'Waiting to invoice',
    empty: 'Nothing waiting. Loads appear here when a dispatcher sends them.',
  },
  {
    value: 'not_sent',
    label: 'Invoiced · not sent',
    empty: 'Every invoice has been sent.',
  },
  {
    value: 'sent',
    label: 'Invoiced · sent',
    empty: 'No sent invoices waiting for payment.',
  },
  { value: 'paid', label: 'Paid', empty: 'No paid invoices yet.' },
]

export function AccountsPage() {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<AccountsTab>('to_invoice')
  const [q, setQ] = useState('')
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const rows = useQuery({
    queryKey: ['accounts', 'loads', tab, q],
    queryFn: () => getAccountsLoads(tab, q),
  })
  const summary = useQuery({
    queryKey: ['accounts', 'summary'],
    queryFn: getAccountsSummary,
  })

  const refresh = () => {
    setPicked(new Set())
    queryClient.invalidateQueries({ queryKey: ['accounts'] })
    queryClient.invalidateQueries({ queryKey: ['loads'] })
    queryClient.invalidateQueries({ queryKey: ['dashboard'] })
  }
  const onError = (e: Error) => toast(e.message, 'error')
  const done = (text: string) => () => (toast(text), refresh())

  const invoice = useMutation({ mutationFn: createInvoice, onError })
  const mark = useMutation({
    mutationFn: ({ id, action }: { id: string; action: InvoiceAction }) =>
      markInvoice(id, action),
    onSuccess: (inv, { action }) =>
      done(
        {
          sent: `Invoice ${inv.invoice_number} marked sent.`,
          unsent: `Invoice ${inv.invoice_number} marked not sent.`,
          paid: `Invoice ${inv.invoice_number} marked paid.`,
          unpaid: `Invoice ${inv.invoice_number} marked unpaid.`,
        }[action],
      )(),
    onError,
  })
  const voidIt = useMutation({
    mutationFn: voidInvoice,
    onSuccess: done('Invoice voided. Its loads are waiting to be invoiced.'),
    onError,
  })
  const email = useMutation({
    mutationFn: ({ id, to }: { id: string; to: string[] }) =>
      emailInvoice(id, { to }),
    onSuccess: (r) =>
      done(`Invoice ${r.invoice.invoice_number}: ${r.detail}`)(),
    onError,
  })
  const reopen = useMutation({
    mutationFn: ({ row, reason }: { row: AccountsRow; reason: string }) =>
      reopenLoad(row.load_id, row.version, reason),
    onSuccess: done('Load reopened and sent back to its dispatcher.'),
    onError,
  })
  const busy = [invoice, mark, voidIt, email, reopen].some((m) => m.isPending)

  const data = rows.data ?? []
  const selected = data.filter((r) => picked.has(r.load_id))
  const customers = new Set(selected.map((r) => r.customer.id))

  function toggle(id: string) {
    const next = new Set(picked)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setPicked(next)
  }

  async function invoiceSelected() {
    if (
      !confirm(
        `Invoice ${selected.length} load(s) for ${selected[0].customer.name}?`,
      )
    )
      return
    // Open the tab inside the click, so the browser does not block it as a pop-up.
    const pdfTab = window.open('', '_blank')
    try {
      const inv = await invoice.mutateAsync(selected.map((r) => r.load_id))
      if (pdfTab) pdfTab.location.href = invoicePdfUrl(inv.id)
      toast(`Invoice ${inv.invoice_number} created. Send it to the customer.`)
      refresh()
    } catch {
      pdfTab?.close()
    }
  }

  function askReopen(r: AccountsRow) {
    const reason = prompt(
      r.invoice_number
        ? `Reopen load #${r.load_number}? Invoice ${r.invoice_number} will be voided and its other loads go back to Waiting to invoice. Reason for the dispatcher:`
        : `Reopen load #${r.load_number} and send it back to ${r.dispatcher_name ?? 'the dispatcher'}? Reason:`,
    )
    if (reason?.trim()) reopen.mutate({ row: r, reason: reason.trim() })
  }

  function askEmail(r: AccountsRow) {
    const to = prompt(`Email invoice ${r.invoice_number} to (comma-separated):`)
    const list = to
      ?.split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    if (list?.length) email.mutate({ id: r.invoice_id!, to: list })
  }

  const invoiced = tab !== 'to_invoice'
  const openInvoice = tab === 'not_sent' || tab === 'sent'
  return (
    <div className="pb-16">
      <PageHeader
        title="Accounts portal"
        subtitle="Loads the dispatchers sent for invoicing. Invoice them, record that the invoice was sent, then paid. Reopen sends a load back to its dispatcher."
        actions={
          <label className="relative">
            <Search
              size={15}
              className="pointer-events-none absolute top-2.5 left-2.5 text-slate-400"
            />
            <input
              className="input w-64 pl-8"
              placeholder="Customer, reference or load #"
              aria-label="Search accounts"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </label>
        }
      />
      <TabButtons
        value={tab}
        onChange={(t) => (setTab(t), setPicked(new Set()))}
        options={TABS.map((t) => {
          const s = summary.data?.[t.value]
          return {
            value: t.value,
            label: (
              <>
                {t.label}
                {s && (
                  <span className="ml-1.5 rounded-full bg-slate-100 px-1.5 text-xs text-slate-600 tabular-nums">
                    {s.count}
                  </span>
                )}
              </>
            ),
          }
        })}
      />
      <QueryState
        query={rows}
        isEmpty={(d) => d.length === 0}
        empty={TABS.find((t) => t.value === tab)!.empty}
      >
        {(list) => (
          <Table
            dense
            head={
              <tr>
                {tab === 'to_invoice' && (
                  <th className="w-8">
                    <input
                      type="checkbox"
                      aria-label="Select all"
                      checked={picked.size === list.length}
                      onChange={(e) =>
                        setPicked(
                          new Set(
                            e.target.checked ? list.map((r) => r.load_id) : [],
                          ),
                        )
                      }
                    />
                  </th>
                )}
                <th>Load</th>
                <th>Customer</th>
                <th>Ref</th>
                <th>Route</th>
                <th>Delivered</th>
                {tab === 'to_invoice' ? (
                  <>
                    <th>Dispatcher</th>
                    <th>Received</th>
                  </>
                ) : (
                  <>
                    <th>Invoice</th>
                    <th>Date</th>
                    <th>{tab === 'paid' ? 'Paid' : 'Due'}</th>
                  </>
                )}
                {tab === 'sent' && <th>Sent</th>}
                {openInvoice && <th className="text-right">Days out</th>}
                <th className="text-right">Total</th>
                <th />
              </tr>
            }
          >
            {list.map((r) => (
              <tr
                key={r.load_id}
                className={picked.has(r.load_id) ? 'bg-teal-50/40' : ''}
              >
                {tab === 'to_invoice' && (
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Select load ${r.load_number}`}
                      checked={picked.has(r.load_id)}
                      onChange={() => toggle(r.load_id)}
                    />
                  </td>
                )}
                <td className="font-medium">
                  <Link
                    to={`/loads/${r.load_id}`}
                    className="text-teal-700 hover:underline"
                  >
                    #{r.load_number}
                  </Link>
                </td>
                <td>{r.customer.name}</td>
                <td>{r.customer_ref ?? '—'}</td>
                <td className="whitespace-nowrap">
                  {r.origin ?? '?'} → {r.destination ?? '?'}
                </td>
                <td className="whitespace-nowrap">
                  {fmtDate(r.delivery_date)}
                </td>
                {tab === 'to_invoice' ? (
                  <>
                    <td>{r.dispatcher_name ?? '—'}</td>
                    <td className="whitespace-nowrap">
                      {fmtShort(r.sent_to_accounts_at)}
                    </td>
                  </>
                ) : (
                  <>
                    <td className="font-medium">{r.invoice_number}</td>
                    <td className="whitespace-nowrap">
                      {fmtDate(r.invoice_date)}
                    </td>
                    <td className="whitespace-nowrap">
                      {fmtDate(tab === 'paid' ? r.paid_at : r.due_date)}
                    </td>
                  </>
                )}
                {tab === 'sent' && (
                  <td className="whitespace-nowrap">
                    {fmtShort(r.invoice_sent_at)}
                  </td>
                )}
                {openInvoice && (
                  <td
                    className={`text-right tabular-nums ${r.due_date && r.due_date < today() ? 'font-medium text-red-700' : ''}`}
                  >
                    {r.days_outstanding}
                  </td>
                )}
                <td className="text-right tabular-nums">
                  {money(r.total_cents)}
                </td>
                <td className="text-right whitespace-nowrap">
                  <div className="inline-flex gap-1.5">
                    {invoiced && r.invoice_id && (
                      <a
                        className="btn py-1"
                        href={invoicePdfUrl(r.invoice_id)}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <FileText size={14} /> PDF
                      </a>
                    )}
                    {tab === 'not_sent' && r.invoice_id && (
                      <>
                        <button
                          className="btn py-1"
                          disabled={busy}
                          onClick={() => askEmail(r)}
                        >
                          <Mail size={14} /> Email
                        </button>
                        <button
                          className="btn py-1"
                          disabled={busy}
                          onClick={() =>
                            mark.mutate({ id: r.invoice_id!, action: 'sent' })
                          }
                        >
                          Mark sent
                        </button>
                      </>
                    )}
                    {tab === 'sent' && r.invoice_id && (
                      <>
                        <button
                          className="btn py-1"
                          disabled={busy}
                          onClick={() =>
                            mark.mutate({ id: r.invoice_id!, action: 'paid' })
                          }
                        >
                          Mark paid
                        </button>
                        <button
                          className="btn py-1"
                          disabled={busy}
                          onClick={() =>
                            mark.mutate({
                              id: r.invoice_id!,
                              action: 'unsent',
                            })
                          }
                        >
                          Not sent
                        </button>
                      </>
                    )}
                    {openInvoice && r.invoice_id && (
                      <button
                        className="btn btn-danger py-1"
                        disabled={busy}
                        onClick={() =>
                          confirm(
                            `Void invoice ${r.invoice_number}? The number is kept (never reused) and its loads go back to Waiting to invoice.`,
                          ) && voidIt.mutate(r.invoice_id!)
                        }
                      >
                        Void
                      </button>
                    )}
                    {tab === 'paid' && r.invoice_id && (
                      <button
                        className="btn py-1"
                        disabled={busy}
                        onClick={() =>
                          confirm(`Mark invoice ${r.invoice_number} unpaid?`) &&
                          mark.mutate({ id: r.invoice_id!, action: 'unpaid' })
                        }
                      >
                        Mark unpaid
                      </button>
                    )}
                    {tab !== 'paid' && (
                      <button
                        className="btn py-1"
                        disabled={busy}
                        title="Send back to the dispatcher"
                        onClick={() => askReopen(r)}
                      >
                        <Undo2 size={14} /> Reopen
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </QueryState>

      {selected.length > 0 && (
        <div className="fixed right-0 bottom-0 left-56 z-10 flex items-center justify-between gap-4 border-t border-slate-200 bg-white px-6 py-3 shadow-[0_-4px_12px_rgba(15,27,45,0.06)]">
          <p className="text-sm">
            <strong>{selected.length}</strong> selected ·{' '}
            <strong className="tabular-nums">
              {money(selected.reduce((sum, r) => sum + r.total_cents, 0))}
            </strong>
          </p>
          <div className="flex items-center gap-3">
            {customers.size > 1 && (
              <span className="text-sm text-amber-700">
                Pick loads of one customer to invoice them together.
              </span>
            )}
            <button
              className="btn btn-primary"
              disabled={customers.size !== 1 || busy}
              onClick={invoiceSelected}
            >
              {invoice.isPending ? 'Invoicing…' : 'Generate invoice'}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
