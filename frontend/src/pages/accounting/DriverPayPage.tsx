import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileText, Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  type DriverPayRow,
  generateSettlement,
  getDriverPay,
  previewSettlement,
  reverseSettlement,
  type SettlementBody,
  type SettlementPreview,
  settlementPdfUrl,
} from '../../api/accounting'
import {
  type Adjustment,
  addAdjustment,
  deleteAdjustment,
} from '../../api/loads'
import { EntityPicker } from '../../components/EntityPicker'
import {
  Field,
  MoneyInput,
  PageHeader,
  QueryState,
  Table,
} from '../../components/ui'
import { fmtDate, isoDate, today } from '../../lib/dates'
import { money } from '../../lib/money'
import { toast } from '../../lib/toast'

const twoWeeksAgo = () => isoDate(new Date(Date.now() - 14 * 86_400_000))
const KIND_LABEL: Record<string, string> = {
  standard: 'Standard pay',
  addition: 'Addition',
  deduction: 'Deduction',
  reimbursement: 'Reimbursement',
  recurring_addition: 'Recurring addition',
  recurring_deduction: 'Recurring deduction',
}

export function DriverPayPage() {
  const queryClient = useQueryClient()
  const [driverId, setDriverId] = useState<string | null>(null)
  const [from, setFrom] = useState(twoWeeksAgo)
  const [to, setTo] = useState(today)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [withRecurring, setWithRecurring] = useState(true)
  const [preview, setPreview] = useState<SettlementPreview | null>(null)

  const report = useQuery({
    queryKey: ['driver-pay', driverId, from, to],
    queryFn: () => getDriverPay(driverId!, from, to),
    enabled: !!driverId,
  })
  const refresh = () => {
    setPreview(null)
    queryClient.invalidateQueries({ queryKey: ['driver-pay'] })
  }
  const onError = (e: Error) => toast(e.message, 'error')

  const body = (): SettlementBody => ({
    driver_id: driverId!,
    period_start: from,
    period_end: to,
    load_ids: [...picked],
    include_recurring: withRecurring,
  })
  const previewIt = useMutation({
    mutationFn: previewSettlement,
    onSuccess: setPreview,
    onError,
  })
  const generate = useMutation({ mutationFn: generateSettlement, onError })
  const reverse = useMutation({
    mutationFn: reverseSettlement,
    onSuccess: () => (
      toast('Settlement reversed. Its loads can be settled again.'),
      refresh()
    ),
    onError,
  })

  async function generateIt() {
    if (
      !confirm(
        `Generate the settlement for ${preview?.driver.name}? Its loads are locked.`,
      )
    )
      return
    const pdfTab = window.open('', '_blank') // opened in the click so it is not blocked
    try {
      const s = await generate.mutateAsync(body())
      if (pdfTab) pdfTab.location.href = settlementPdfUrl(s.id)
      toast(`Settlement generated: ${money(s.total_cents)}.`)
      setPicked(new Set())
      refresh()
    } catch {
      pdfTab?.close()
    }
  }

  function toggle(id: string) {
    const next = new Set(picked)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setPicked(next)
    setPreview(null)
  }

  return (
    <div>
      <PageHeader
        title="Driver Pay"
        subtitle="Pick a driver and a delivery-date range, tick loads, preview, then generate."
      />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="w-72">
          <span className="label">Driver</span>
          <EntityPicker
            list="drivers"
            ariaLabel="Driver"
            value={driverId}
            onChange={(id) => (
              setDriverId(id),
              setPicked(new Set()),
              setPreview(null)
            )}
          />
        </div>
        <Field label="Delivered from">
          <input
            type="date"
            className="input"
            value={from}
            onChange={(e) => setFrom(e.target.value)}
          />
        </Field>
        <Field label="to">
          <input
            type="date"
            className="input"
            value={to}
            onChange={(e) => setTo(e.target.value)}
          />
        </Field>
      </div>

      {!driverId ? (
        <div className="rounded-lg border border-dashed border-slate-300 p-10 text-center text-sm text-slate-500">
          Choose a driver to see their unsettled loads.
        </div>
      ) : (
        <QueryState query={report}>
          {(data) => (
            <div className="space-y-6">
              {data.loads.length === 0 ? (
                <div className="rounded-lg border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">
                  No unsettled delivered loads for {data.driver.name} in this
                  range.
                </div>
              ) : (
                <Table
                  dense
                  head={
                    <tr>
                      <th className="w-8">
                        <input
                          type="checkbox"
                          aria-label="Select all"
                          checked={picked.size === data.loads.length}
                          onChange={(e) => {
                            setPreview(null)
                            setPicked(
                              new Set(
                                e.target.checked
                                  ? data.loads.map((l) => l.load_id)
                                  : [],
                              ),
                            )
                          }}
                        />
                      </th>
                      <th>Load</th>
                      <th>Delivered</th>
                      <th>Route</th>
                      <th>Pay basis</th>
                      <th className="text-right">Standard</th>
                      <th>Adjustments</th>
                      <th className="text-right">Total</th>
                    </tr>
                  }
                >
                  {data.loads.map((row) => (
                    <LoadPayRow
                      key={row.load_id}
                      row={row}
                      picked={picked.has(row.load_id)}
                      onToggle={() => toggle(row.load_id)}
                      onChanged={refresh}
                    />
                  ))}
                </Table>
              )}

              {data.loads.length > 0 && (
                <div className="flex flex-wrap items-center gap-4 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3">
                  <p className="text-sm">
                    <strong>{picked.size}</strong> load(s) ·{' '}
                    <strong className="tabular-nums">
                      {money(
                        data.loads
                          .filter((l) => picked.has(l.load_id))
                          .reduce((s, l) => s + l.total_cents, 0),
                      )}
                    </strong>{' '}
                    before recurring items
                  </p>
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={withRecurring}
                      onChange={(e) => (
                        setWithRecurring(e.target.checked),
                        setPreview(null)
                      )}
                    />
                    Include recurring items
                    {data.recurring_items.length > 0 ? (
                      <span className="text-slate-500">
                        (
                        {data.recurring_items
                          .map(
                            (i) =>
                              `${i.description} ${i.kind === 'deduction' ? '−' : '+'}${money(i.amount_cents)}`,
                          )
                          .join(', ')}
                        )
                      </span>
                    ) : (
                      <span className="text-slate-500">(none set up)</span>
                    )}
                  </label>
                  <button
                    className="btn ml-auto"
                    disabled={picked.size === 0 || previewIt.isPending}
                    onClick={() => previewIt.mutate(body())}
                  >
                    {previewIt.isPending ? 'Previewing…' : 'Preview'}
                  </button>
                </div>
              )}

              {preview && (
                <section className="rounded-lg border border-teal-200 bg-white p-4">
                  <h2 className="mb-2 text-sm font-semibold text-slate-900">
                    Preview: {preview.driver.name},{' '}
                    {fmtDate(preview.period_start)} –{' '}
                    {fmtDate(preview.period_end)}
                  </h2>
                  <table className="w-full text-sm">
                    <tbody className="divide-y divide-slate-100">
                      {preview.lines.map((ln, i) => (
                        <tr key={i}>
                          <td className="py-1.5 pr-3 text-xs whitespace-nowrap text-slate-500">
                            {KIND_LABEL[ln.kind] ?? ln.kind}
                          </td>
                          <td className="py-1.5">{ln.description}</td>
                          <td
                            className={`py-1.5 text-right tabular-nums ${ln.amount_cents < 0 ? 'text-red-700' : ''}`}
                          >
                            {money(ln.amount_cents)}
                          </td>
                        </tr>
                      ))}
                      <tr className="font-semibold">
                        <td colSpan={2} className="py-2">
                          Net pay
                        </td>
                        <td className="py-2 text-right tabular-nums">
                          {money(preview.total_cents)}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                  <div className="mt-3 flex justify-end gap-2">
                    <button className="btn" onClick={() => setPreview(null)}>
                      Cancel
                    </button>
                    <button
                      className="btn btn-primary"
                      disabled={generate.isPending}
                      onClick={generateIt}
                    >
                      {generate.isPending
                        ? 'Generating…'
                        : 'Generate settlement'}
                    </button>
                  </div>
                </section>
              )}

              <section>
                <h2 className="mb-2 text-sm font-semibold text-slate-900">
                  Past settlements
                </h2>
                {data.settlements.length === 0 ? (
                  <p className="text-sm text-slate-500">None yet.</p>
                ) : (
                  <Table
                    dense
                    head={
                      <tr>
                        <th>Period</th>
                        <th>Generated</th>
                        <th className="text-right">Loads</th>
                        <th className="text-right">Net pay</th>
                        <th>Status</th>
                        <th />
                      </tr>
                    }
                  >
                    {data.settlements.map((s) => (
                      <tr
                        key={s.id}
                        className={
                          s.status === 'reversed' ? 'text-slate-400' : ''
                        }
                      >
                        <td className="whitespace-nowrap">
                          {fmtDate(s.period_start)} – {fmtDate(s.period_end)}
                        </td>
                        <td>{fmtDate(s.created_at)}</td>
                        <td className="text-right">{s.load_count}</td>
                        <td className="text-right tabular-nums">
                          {money(s.total_cents)}
                        </td>
                        <td>
                          <span
                            className={`rounded-full px-2 py-0.5 text-xs font-medium ${s.status === 'generated' ? 'bg-teal-50 text-teal-700' : 'bg-slate-100 text-slate-500'}`}
                          >
                            {s.status === 'generated'
                              ? 'Generated'
                              : 'Reversed'}
                          </span>
                        </td>
                        <td className="text-right whitespace-nowrap">
                          <div className="inline-flex gap-1.5">
                            <a
                              className="btn py-1"
                              href={settlementPdfUrl(s.id)}
                              target="_blank"
                              rel="noreferrer"
                            >
                              <FileText size={14} /> PDF
                            </a>
                            {s.status === 'generated' && (
                              <button
                                className="btn btn-danger py-1"
                                disabled={reverse.isPending}
                                onClick={() =>
                                  confirm(
                                    'Reverse this settlement? Its loads are unlocked and can be settled again.',
                                  ) && reverse.mutate(s.id)
                                }
                              >
                                Reverse
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </Table>
                )}
              </section>
            </div>
          )}
        </QueryState>
      )}
    </div>
  )
}

/** One load: standard pay plus its adjustments, editable inline before settlement. */
function LoadPayRow({
  row,
  picked,
  onToggle,
  onChanged,
}: {
  row: DriverPayRow
  picked: boolean
  onToggle: () => void
  onChanged: () => void
}) {
  const [adding, setAdding] = useState(false)
  const [kind, setKind] = useState<Adjustment['kind']>('deduction')
  const [description, setDescription] = useState('')
  const [amount, setAmount] = useState<number | null>(null)
  const onError = (e: Error) => toast(e.message, 'error')

  const add = useMutation({
    mutationFn: () =>
      addAdjustment(row.load_id, {
        kind,
        description,
        amount_cents: amount ?? 0,
      }),
    onSuccess: () => {
      setAdding(false)
      setDescription('')
      setAmount(null)
      onChanged()
    },
    onError,
  })
  const remove = useMutation({
    mutationFn: (id: string) => deleteAdjustment(row.load_id, id),
    onSuccess: onChanged,
    onError,
  })

  function submit(e: FormEvent) {
    e.preventDefault()
    if (!amount || amount <= 0)
      return toast('Enter an amount above zero.', 'error')
    add.mutate()
  }

  return (
    <>
      <tr className={picked ? 'bg-teal-50/40' : ''}>
        <td>
          <input
            type="checkbox"
            aria-label={`Select load ${row.load_number}`}
            checked={picked}
            onChange={onToggle}
          />
        </td>
        <td className="font-medium">
          <Link
            to={`/loads/${row.load_id}`}
            className="text-teal-700 hover:underline"
          >
            #{row.load_number}
          </Link>
        </td>
        <td className="whitespace-nowrap">{fmtDate(row.delivery_date)}</td>
        <td className="whitespace-nowrap">
          {row.origin ?? '?'} → {row.destination ?? '?'}
        </td>
        <td className="text-slate-600">{row.pay_basis}</td>
        <td className="text-right tabular-nums">
          {money(row.standard_pay_cents)}
        </td>
        <td>
          <div className="flex flex-wrap items-center gap-1">
            {row.adjustments.map((a) => (
              <span
                key={a.id}
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs ring-1 ring-inset ${a.kind === 'deduction' ? 'bg-red-50 text-red-800 ring-red-200' : 'bg-slate-50 text-slate-700 ring-slate-200'}`}
              >
                {a.description} {a.kind === 'deduction' ? '−' : '+'}
                {money(a.amount_cents)}
                <button
                  aria-label={`Remove ${a.description}`}
                  className="text-slate-400 hover:text-slate-800"
                  disabled={remove.isPending}
                  onClick={() => remove.mutate(a.id)}
                >
                  <X size={12} />
                </button>
              </span>
            ))}
            <button
              className="inline-flex items-center gap-0.5 text-xs font-medium text-teal-700 hover:underline"
              onClick={() => setAdding((v) => !v)}
            >
              <Plus size={12} /> Adjustment
            </button>
          </div>
        </td>
        <td className="text-right font-medium tabular-nums">
          {money(row.total_cents)}
        </td>
      </tr>
      {adding && (
        <tr className="bg-slate-50">
          <td />
          <td colSpan={7}>
            <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
              <select
                aria-label="Kind"
                className="input w-40 py-1.5"
                value={kind}
                onChange={(e) => setKind(e.target.value as Adjustment['kind'])}
              >
                <option value="addition">Addition</option>
                <option value="deduction">Deduction</option>
                <option value="reimbursement">Reimbursement</option>
              </select>
              <input
                aria-label="Description"
                className="input w-64 py-1.5"
                placeholder="e.g. Fuel advance"
                required
                maxLength={255}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
              <div className="w-32">
                <MoneyInput
                  ariaLabel="Amount"
                  value={amount}
                  onChange={setAmount}
                />
              </div>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={add.isPending}
              >
                Add
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => setAdding(false)}
              >
                Cancel
              </button>
            </form>
          </td>
        </tr>
      )}
    </>
  )
}
