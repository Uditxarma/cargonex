import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileText, Search } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  createInvoice,
  getReceivables,
  invoicePdfUrl,
  markInvoicePaid,
  markInvoiceUnpaid,
  type ReceivableRow,
  type ReceivablesTab,
  voidInvoice,
} from '../../api/accounting'
import { moveLoad } from '../../api/loads'
import { PageHeader, QueryState, TabButtons, Table } from '../../components/ui'
import { fmtDate, today } from '../../lib/dates'
import { money } from '../../lib/money'
import { toast } from '../../lib/toast'

const TABS: { value: ReceivablesTab; label: string; empty: string }[] = [
  {
    value: 'delivered',
    label: 'Delivered',
    empty: 'No delivered loads waiting to be completed.',
  },
  {
    value: 'completed',
    label: 'Completed',
    empty: 'No completed loads waiting for an invoice.',
  },
  { value: 'invoiced', label: 'Invoiced', empty: 'No open invoices.' },
  { value: 'paid', label: 'Paid', empty: 'No paid invoices yet.' },
]

export function ReceivablesPage() {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<ReceivablesTab>('delivered')
  const [q, setQ] = useState('')
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const rows = useQuery({
    queryKey: ['receivables', tab, q],
    queryFn: () => getReceivables(tab, q),
  })

  const refresh = () => {
    setPicked(new Set())
    queryClient.invalidateQueries({ queryKey: ['receivables'] })
    queryClient.invalidateQueries({ queryKey: ['loads'] })
    queryClient.invalidateQueries({ queryKey: ['dashboard'] })
  }
  const onError = (e: Error) => toast(e.message, 'error')
  const done = (text: string) => () => (toast(text), refresh())

  const complete = useMutation({
    mutationFn: (r: ReceivableRow) =>
      moveLoad(r.load_id, 'completed', r.version),
    onSuccess: done('Load marked Completed.'),
    onError,
  })
  const invoice = useMutation({ mutationFn: createInvoice, onError })
  const voidIt = useMutation({
    mutationFn: voidInvoice,
    onSuccess: done('Invoice voided. The load is back in Completed.'),
    onError,
  })
  const paid = useMutation({
    mutationFn: markInvoicePaid,
    onSuccess: done('Invoice marked paid.'),
    onError,
  })
  const unpaid = useMutation({
    mutationFn: markInvoiceUnpaid,
    onSuccess: done('Invoice marked unpaid.'),
    onError,
  })
  const busy = [complete, invoice, voidIt, paid, unpaid].some(
    (m) => m.isPending,
  )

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
      toast(`Invoice ${inv.invoice_number} created.`)
      refresh()
    } catch {
      pdfTab?.close()
    }
  }

  const invoiceCols = tab === 'invoiced' || tab === 'paid'
  return (
    <div className="pb-16">
      <PageHeader
        title="Receivables"
        subtitle="Delivered → Completed → Invoiced → Paid. Only Completed loads can be invoiced."
        actions={
          <label className="relative">
            <Search
              size={15}
              className="pointer-events-none absolute top-2.5 left-2.5 text-slate-400"
            />
            <input
              className="input w-64 pl-8"
              placeholder="Customer, reference or load #"
              aria-label="Search receivables"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </label>
        }
      />
      <TabButtons
        value={tab}
        onChange={(t) => (setTab(t), setPicked(new Set()))}
        options={TABS.map((t) => ({ value: t.value, label: t.label }))}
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
                <th>Load</th>
                <th>Customer</th>
                <th>Ref</th>
                <th>Route</th>
                <th>Delivered</th>
                {invoiceCols && (
                  <>
                    <th>Invoice</th>
                    <th>Date</th>
                    <th>{tab === 'paid' ? 'Paid' : 'Due'}</th>
                  </>
                )}
                {tab === 'invoiced' && <th className="text-right">Days out</th>}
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
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Select load ${r.load_number}`}
                    checked={picked.has(r.load_id)}
                    onChange={() => toggle(r.load_id)}
                  />
                </td>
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
                {invoiceCols && (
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
                {tab === 'invoiced' && (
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
                    {tab === 'delivered' && (
                      <button
                        className="btn py-1"
                        disabled={busy}
                        onClick={() => complete.mutate(r)}
                      >
                        Mark completed
                      </button>
                    )}
                    {invoiceCols && r.invoice_id && (
                      <a
                        className="btn py-1"
                        href={invoicePdfUrl(r.invoice_id)}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <FileText size={14} /> PDF
                      </a>
                    )}
                    {tab === 'invoiced' && r.invoice_id && (
                      <>
                        <button
                          className="btn py-1"
                          disabled={busy}
                          onClick={() => paid.mutate(r.invoice_id!)}
                        >
                          Mark paid
                        </button>
                        <button
                          className="btn btn-danger py-1"
                          disabled={busy}
                          onClick={() =>
                            confirm(
                              `Un-invoice ${r.invoice_number}? It is voided (the number is kept, never reused) and the load goes back to Completed.`,
                            ) && voidIt.mutate(r.invoice_id!)
                          }
                        >
                          Un-invoice
                        </button>
                      </>
                    )}
                    {tab === 'paid' && r.invoice_id && (
                      <button
                        className="btn py-1"
                        disabled={busy}
                        onClick={() =>
                          confirm(`Mark invoice ${r.invoice_number} unpaid?`) &&
                          unpaid.mutate(r.invoice_id!)
                        }
                      >
                        Mark unpaid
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
          {tab === 'completed' && (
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
                {invoice.isPending ? 'Invoicing…' : 'Invoice selected'}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
