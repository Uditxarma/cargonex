import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileText } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  type CarrierPayRow,
  type CarrierTab,
  getCarrierPay,
  payBills,
  paymentsPdfUrl,
  receiveBill,
  unpayBill,
} from '../../api/accounting'
import { Drawer } from '../../components/Drawer'
import {
  Field,
  MoneyInput,
  PageHeader,
  QueryState,
  TabButtons,
  Table,
} from '../../components/ui'
import { fmtDate, today } from '../../lib/dates'
import { money } from '../../lib/money'
import { toast } from '../../lib/toast'

const TABS: { value: CarrierTab; label: string; empty: string }[] = [
  {
    value: 'unbilled',
    label: 'Needs bill',
    empty: 'Every delivered carrier load has a bill.',
  },
  { value: 'received', label: 'Received', empty: 'No unpaid carrier bills.' },
  { value: 'paid', label: 'Paid', empty: 'No paid carrier bills yet.' },
]

function agingClass(days: number | null) {
  if (days == null) return ''
  if (days >= 45) return 'font-medium text-red-700'
  if (days >= 30) return 'font-medium text-amber-700'
  return ''
}

export function CarrierPayPage() {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<CarrierTab>('unbilled')
  const [picked, setPicked] = useState<Set<string>>(new Set()) // bill ids
  const [billing, setBilling] = useState<CarrierPayRow | null>(null)
  const [paying, setPaying] = useState(false)
  const [paidIds, setPaidIds] = useState<string[] | null>(null)

  const rows = useQuery({
    queryKey: ['carrier-pay', tab],
    queryFn: () => getCarrierPay(tab),
  })
  const refresh = () => {
    setPicked(new Set())
    queryClient.invalidateQueries({ queryKey: ['carrier-pay'] })
  }
  const onError = (e: Error) => toast(e.message, 'error')

  const unpay = useMutation({
    mutationFn: unpayBill,
    onSuccess: () => (toast('Bill marked unpaid.'), refresh()),
    onError,
  })

  const data = rows.data ?? []
  const selected = data.filter((r) => r.bill && picked.has(r.bill.id))

  function toggle(id: string) {
    const next = new Set(picked)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setPicked(next)
  }

  return (
    <div className="pb-16">
      <PageHeader
        title="Carrier Pay"
        subtitle="Receive each carrier's bill, then pay bills in a batch with a cheque or ACH reference."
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
                {tab === 'received' && (
                  <th className="w-8">
                    <input
                      type="checkbox"
                      aria-label="Select all"
                      checked={picked.size === list.length}
                      onChange={(e) =>
                        setPicked(
                          new Set(
                            e.target.checked ? list.map((r) => r.bill!.id) : [],
                          ),
                        )
                      }
                    />
                  </th>
                )}
                <th>Load</th>
                <th>Carrier</th>
                <th>Route</th>
                <th>Delivered</th>
                {tab !== 'unbilled' && (
                  <>
                    <th>Carrier inv #</th>
                    <th>Received</th>
                  </>
                )}
                {tab === 'received' && <th className="text-right">Aging</th>}
                {tab === 'paid' && (
                  <>
                    <th>Paid</th>
                    <th>Reference</th>
                  </>
                )}
                <th className="text-right">Agreed</th>
                {tab !== 'unbilled' && <th className="text-right">Bill</th>}
                <th />
              </tr>
            }
          >
            {list.map((r) => {
              const bill = r.bill
              const off = bill && bill.amount_cents !== r.agreed_cents
              return (
                <tr
                  key={r.load_id}
                  className={bill && picked.has(bill.id) ? 'bg-teal-50/40' : ''}
                >
                  {tab === 'received' && (
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Select bill for load ${r.load_number}`}
                        checked={picked.has(bill!.id)}
                        onChange={() => toggle(bill!.id)}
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
                  <td>{r.carrier.name}</td>
                  <td className="whitespace-nowrap">
                    {r.origin ?? '?'} → {r.destination ?? '?'}
                  </td>
                  <td className="whitespace-nowrap">
                    {fmtDate(r.delivery_date)}
                  </td>
                  {bill && (
                    <>
                      <td>{bill.carrier_invoice_number}</td>
                      <td className="whitespace-nowrap">
                        {fmtDate(bill.received_date)}
                      </td>
                    </>
                  )}
                  {tab === 'received' && (
                    <td
                      className={`text-right tabular-nums ${agingClass(r.aging_days)}`}
                    >
                      {r.aging_days} d
                    </td>
                  )}
                  {tab === 'paid' && bill && (
                    <>
                      <td className="whitespace-nowrap">
                        {fmtDate(bill.paid_at)}
                      </td>
                      <td>{bill.paid_reference}</td>
                    </>
                  )}
                  <td className="text-right tabular-nums">
                    {money(r.agreed_cents)}
                  </td>
                  {bill && (
                    <td
                      className={`text-right tabular-nums ${off ? 'font-medium text-amber-700' : ''}`}
                      title={
                        off ? 'Differs from the agreed carrier cost' : undefined
                      }
                    >
                      {money(bill.amount_cents)}
                    </td>
                  )}
                  <td className="text-right whitespace-nowrap">
                    {tab === 'unbilled' && (
                      <button
                        className="btn py-1"
                        onClick={() => setBilling(r)}
                      >
                        Receive bill
                      </button>
                    )}
                    {tab === 'paid' && bill && (
                      <div className="inline-flex gap-1.5">
                        <a
                          className="btn py-1"
                          href={paymentsPdfUrl([bill.id])}
                          target="_blank"
                          rel="noreferrer"
                        >
                          <FileText size={14} /> PDF
                        </a>
                        <button
                          className="btn btn-danger py-1"
                          disabled={unpay.isPending}
                          onClick={() =>
                            confirm(
                              `Unpay the bill for load #${r.load_number}?`,
                            ) && unpay.mutate(bill.id)
                          }
                        >
                          Unpay
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              )
            })}
          </Table>
        )}
      </QueryState>

      {tab === 'received' && selected.length > 0 && (
        <div className="fixed right-0 bottom-0 left-56 z-10 flex items-center justify-between gap-4 border-t border-slate-200 bg-white px-6 py-3 shadow-[0_-4px_12px_rgba(15,27,45,0.06)]">
          <p className="text-sm">
            <strong>{selected.length}</strong> bill(s) ·{' '}
            <strong className="tabular-nums">
              {money(selected.reduce((s, r) => s + r.bill!.amount_cents, 0))}
            </strong>
          </p>
          <button className="btn btn-primary" onClick={() => setPaying(true)}>
            Pay selected
          </button>
        </div>
      )}

      <Drawer
        open={billing !== null}
        title="Receive carrier bill"
        onClose={() => setBilling(null)}
      >
        {billing && (
          <ReceiveBillForm
            row={billing}
            onDone={() => {
              setBilling(null)
              refresh()
            }}
          />
        )}
      </Drawer>

      <Drawer
        open={paying || paidIds !== null}
        title={paidIds ? 'Bills paid' : 'Pay carrier bills'}
        onClose={() => (setPaying(false), setPaidIds(null))}
      >
        {paidIds ? (
          <div className="space-y-4 text-sm">
            <p>{paidIds.length} bill(s) marked paid.</p>
            <a
              className="btn btn-primary"
              href={paymentsPdfUrl(paidIds)}
              target="_blank"
              rel="noreferrer"
            >
              <FileText size={15} /> Payment summary PDF
            </a>
            <div>
              <button className="btn" onClick={() => setPaidIds(null)}>
                Done
              </button>
            </div>
          </div>
        ) : (
          paying && (
            <PayForm
              bills={selected}
              onDone={(ids) => {
                setPaying(false)
                setPaidIds(ids)
                refresh()
              }}
            />
          )
        )}
      </Drawer>
    </div>
  )
}

function ReceiveBillForm({
  row,
  onDone,
}: {
  row: CarrierPayRow
  onDone: () => void
}) {
  const [number, setNumber] = useState('')
  const [received, setReceived] = useState(today)
  const [amount, setAmount] = useState<number | null>(row.agreed_cents)
  const save = useMutation({
    mutationFn: receiveBill,
    onSuccess: (bill) => {
      toast(`Bill ${bill.carrier_invoice_number} received.`)
      if (bill.warning) toast(bill.warning, 'error')
      onDone()
    },
  })
  const diff = amount == null ? 0 : amount - row.agreed_cents

  function submit(e: FormEvent) {
    e.preventDefault()
    if (amount == null) return
    save.mutate({
      load_id: row.load_id,
      carrier_invoice_number: number,
      received_date: received,
      amount_cents: amount,
    })
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <p className="text-sm text-slate-600">
        Load <strong>#{row.load_number}</strong> · {row.carrier.name} · agreed
        cost <strong>{money(row.agreed_cents)}</strong>
      </p>
      {save.error && (
        <p role="alert" className="alert-error">
          {save.error.message}
        </p>
      )}
      <Field label="Carrier invoice #">
        <input
          className="input"
          required
          maxLength={100}
          autoFocus
          value={number}
          onChange={(e) => setNumber(e.target.value)}
        />
      </Field>
      <Field label="Date received">
        <input
          type="date"
          className="input"
          required
          value={received}
          onChange={(e) => setReceived(e.target.value)}
        />
      </Field>
      <Field label="Amount">
        <MoneyInput value={amount} onChange={setAmount} />
      </Field>
      {diff !== 0 && (
        <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          This differs from the agreed carrier cost by {money(diff)}.
        </p>
      )}
      <div className="flex gap-2 pt-2">
        <button
          type="submit"
          className="btn btn-primary"
          disabled={save.isPending || amount == null}
        >
          {save.isPending ? 'Saving…' : 'Save bill'}
        </button>
      </div>
    </form>
  )
}

function PayForm({
  bills,
  onDone,
}: {
  bills: CarrierPayRow[]
  onDone: (ids: string[]) => void
}) {
  const [reference, setReference] = useState('')
  const ids = bills.map((b) => b.bill!.id)
  const pay = useMutation({
    mutationFn: () => payBills(ids, reference),
    onSuccess: () => (toast(`${ids.length} bill(s) paid.`), onDone(ids)),
  })

  function submit(e: FormEvent) {
    e.preventDefault()
    if (confirm(`Mark ${ids.length} bill(s) paid with reference ${reference}?`))
      pay.mutate()
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {pay.error && (
        <p role="alert" className="alert-error">
          {pay.error.message}
        </p>
      )}
      <p className="text-sm text-slate-600">
        {ids.length} bill(s) totalling{' '}
        <strong>
          {money(bills.reduce((s, b) => s + b.bill!.amount_cents, 0))}
        </strong>
      </p>
      <Field label="Payment reference" hint="Cheque or ACH number">
        <input
          className="input"
          required
          maxLength={100}
          autoFocus
          value={reference}
          onChange={(e) => setReference(e.target.value)}
        />
      </Field>
      <button
        type="submit"
        className="btn btn-primary"
        disabled={pay.isPending}
      >
        {pay.isPending ? 'Paying…' : 'Mark paid'}
      </button>
    </form>
  )
}
