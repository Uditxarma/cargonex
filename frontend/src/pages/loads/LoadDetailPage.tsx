import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  Copy,
  FileUp,
  MessageSquarePlus,
  Pencil,
  Phone,
  Trash2,
} from 'lucide-react'
import { type DragEvent, type FormEvent, type ReactNode, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  deleteFile,
  type FileCategory,
  fileUrl,
  listFiles,
  uploadFile,
} from '../../api/files'
import {
  type Adjustment,
  addAdjustment,
  addCheckCall,
  deleteAdjustment,
  duplicateLoad,
  getLoad,
  listEvents,
  type Load,
  type LoadEvent,
  moveLoad,
} from '../../api/loads'
import { useMe } from '../../auth/useMe'
import {
  MoneyInput,
  PageHeader,
  QueryState,
  StatusBadge,
  TabButtons,
} from '../../components/ui'
import { fmtDate, fmtDateTime } from '../../lib/dates'
import { money, PAY_TYPE_LABEL, payRateLabel, percent } from '../../lib/money'
import { STATUS, type Status } from '../../lib/status'
import { toast } from '../../lib/toast'
import { DocumentsTab } from './DocumentsTab'

type Tab = 'overview' | 'documents' | 'files' | 'history' | 'pay'

export function LoadDetailPage() {
  const { id } = useParams()
  const query = useQuery({
    queryKey: ['load', id],
    queryFn: () => getLoad(id!),
  })
  return (
    <QueryState query={query}>{(load) => <Detail load={load} />}</QueryState>
  )
}

function Detail({ load }: { load: Load }) {
  const role = useMe().data!.role
  const canDispatch = role !== 'accounting'
  const canMoney = role !== 'dispatcher'
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [params, setParams] = useSearchParams()
  const tab = (params.get('tab') as Tab) ?? 'overview'

  const refresh = (saved?: Load) => {
    if (saved) queryClient.setQueryData(['load', saved.id], saved)
    queryClient.invalidateQueries({ queryKey: ['loads'] })
    queryClient.invalidateQueries({ queryKey: ['load-events', load.id] })
  }
  const move = useMutation({
    mutationFn: (to: Status) => moveLoad(load.id, to, load.version),
    onSuccess: (saved) => {
      refresh(saved)
      toast(
        `Now ${STATUS[saved.status].label}${saved.load_number && !load.load_number ? ` as load #${saved.load_number}` : ''}.`,
      )
    },
    onError: (e) => {
      toast(e.message, 'error')
      queryClient.invalidateQueries({ queryKey: ['load', load.id] })
    },
  })
  const duplicate = useMutation({
    mutationFn: () => duplicateLoad(load.id),
    onSuccess: (copy) => {
      refresh()
      toast('Copied. Set the new dates and assignment.')
      navigate(`/loads/${copy.id}/edit`)
    },
    onError: (e) => toast(e.message, 'error'),
  })

  const who = load.driver ?? load.carrier
  const tabs: { value: Tab; label: string }[] = [
    { value: 'overview', label: 'Overview' },
    { value: 'documents', label: 'Documents' },
    { value: 'files', label: 'Files' },
    { value: 'history', label: 'History & check calls' },
  ]
  if (canMoney && load.assignment_type === 'driver')
    tabs.push({ value: 'pay', label: 'Driver pay adjustments' })

  return (
    <div>
      <PageHeader
        title={
          <span className="flex items-center gap-3">
            {load.load_number ? `Load #${load.load_number}` : 'Pending load'}
            <StatusBadge status={load.status} />
            {load.invoice_number && (
              <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
                Invoice {load.invoice_number} · {load.invoice_status}
              </span>
            )}
          </span>
        }
        subtitle={
          <>
            {load.customer.name}
            {load.customer_ref && ` · Ref ${load.customer_ref}`}
            {load.equipment_type && ` · ${load.equipment_type}`}
            {who && ` · ${who.name}`}
            {load.truck && ` · Truck ${load.truck.name}`}
          </>
        }
        actions={
          <>
            {load.allowed_moves.map((s) => (
              <button
                key={s}
                className={
                  s === 'deleted' || s === 'refused' ? 'btn btn-danger' : 'btn'
                }
                disabled={move.isPending}
                onClick={() =>
                  (s !== 'deleted' ||
                    confirm('Delete this load? You can restore it later.')) &&
                  move.mutate(s)
                }
              >
                {load.status === 'refused' || load.status === 'deleted'
                  ? `Restore to ${STATUS[s].label}`
                  : `→ ${STATUS[s].label}`}
              </button>
            ))}
            {canDispatch && (
              <>
                <button
                  className="btn"
                  onClick={() => duplicate.mutate()}
                  disabled={duplicate.isPending}
                >
                  <Copy size={15} /> Duplicate
                </button>
                {!load.locked_reason && (
                  <Link
                    to={`/loads/${load.id}/edit`}
                    className="btn btn-primary"
                  >
                    <Pencil size={15} /> Edit
                  </Link>
                )}
              </>
            )}
          </>
        }
      />
      {load.locked_reason && (
        <p className="mb-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600">
          {load.locked_reason}
        </p>
      )}

      <TabButtons
        value={tabs.some((t) => t.value === tab) ? tab : 'overview'}
        onChange={(t) =>
          setParams(t === 'overview' ? {} : { tab: t }, { replace: true })
        }
        options={tabs}
      />

      {tab === 'documents' ? (
        <DocumentsTab load={load} />
      ) : tab === 'files' ? (
        <FilesTab load={load} />
      ) : tab === 'history' ? (
        <HistoryTab load={load} canAdd={canDispatch} />
      ) : tab === 'pay' && canMoney ? (
        <PayTab
          load={load}
          onChange={() =>
            queryClient.invalidateQueries({ queryKey: ['load', load.id] })
          }
        />
      ) : (
        <Overview load={load} />
      )}
    </div>
  )
}

// ---- Overview ---------------------------------------------------------------------------------

function Box({
  title,
  children,
  className = '',
}: {
  title: string
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`rounded-lg border border-slate-200 p-4 ${className}`}>
      <h2 className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">
        {title}
      </h2>
      {children}
    </section>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-0.5 text-sm">
      <span className="text-slate-500">{label}</span>
      <span className="text-right tabular-nums">{children}</span>
    </div>
  )
}

function Overview({ load }: { load: Load }) {
  const m = load.money
  const c = m.customer
  const fsc = (type: string, value: number) =>
    type === 'percent' ? ` (${value / 100}%)` : ''
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Box title="Stops" className="lg:col-span-2">
        {load.stops.length === 0 ? (
          <p className="text-sm text-slate-500">No stops yet.</p>
        ) : (
          <ol className="space-y-3">
            {load.stops.map((s) => (
              <li
                key={s.id}
                className={`border-l-4 pl-3 ${s.stop_type === 'pickup' ? 'border-sky-500' : 'border-emerald-500'}`}
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="font-medium">
                    <span className="mr-2 text-xs text-slate-500 uppercase">
                      {s.stop_type}
                    </span>
                    {s.location_name}
                  </p>
                  <p className="text-sm text-slate-600">
                    {fmtDate(s.date)}
                    {s.time_from && ` · ${s.time_from.slice(0, 5)}`}
                    {s.time_to && `–${s.time_to.slice(0, 5)}`}
                  </p>
                </div>
                <p className="text-sm text-slate-600">
                  {[s.address, s.city, s.state].filter(Boolean).join(', ')}
                </p>
                <p className="text-xs text-slate-500">
                  {[
                    s.reference_numbers && `Ref ${s.reference_numbers}`,
                    s.commodity,
                    s.pieces != null && `${s.pieces} pcs`,
                    s.weight_lbs != null &&
                      `${s.weight_lbs.toLocaleString()} lbs`,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
                {(s.notes || s.location_notes) && (
                  <p className="text-xs text-slate-600 italic">
                    {[s.notes, s.location_notes].filter(Boolean).join(' — ')}
                  </p>
                )}
              </li>
            ))}
          </ol>
        )}
      </Box>

      <Box title="Money">
        <Row label="Line haul">{money(c.line_haul)}</Row>
        <Row label="Extra P/D">{money(c.pd)}</Row>
        <Row label={`FSC${fsc(load.cust_fsc_type, load.cust_fsc_value)}`}>
          {money(c.fsc)}
        </Row>
        <Row label="Other charges">{money(c.other)}</Row>
        <div className="my-1 border-t border-slate-200" />
        <Row label="Customer total">
          <strong>{money(c.total)}</strong>
        </Row>
        <Row
          label={
            load.assignment_type === 'carrier' ? 'Carrier cost' : 'Driver pay'
          }
        >
          {money(m.cost_cents)}
        </Row>
        <Row label="Margin">
          <strong className={m.margin_cents < 0 ? 'text-red-700' : ''}>
            {money(m.margin_cents)} · {percent(m.margin_bp)}
          </strong>
        </Row>
      </Box>

      <Box title="Assignment">
        {load.assignment_type === 'none' && (
          <p className="text-sm text-slate-500">Not assigned yet.</p>
        )}
        {load.driver && (
          <>
            <Row label="Driver">{load.driver.name}</Row>
            {load.driver.phone && (
              <Row label="Phone">
                <a
                  className="inline-flex items-center gap-1 text-teal-700"
                  href={`tel:${load.driver.phone}`}
                >
                  <Phone size={12} /> {load.driver.phone}
                </a>
              </Row>
            )}
            <Row label="Truck / trailer">
              {load.truck?.name ?? '—'} / {load.trailer?.name ?? '—'}
            </Row>
            {load.driver_pay_type && load.driver_pay_rate != null && (
              <Row label="Pay override">
                {PAY_TYPE_LABEL[load.driver_pay_type]} ·{' '}
                {payRateLabel(load.driver_pay_type, load.driver_pay_rate)}
              </Row>
            )}
          </>
        )}
        {load.carrier && (
          <>
            <Row label="Carrier">{load.carrier.name}</Row>
            {load.carrier.phone && (
              <Row label="Phone">{load.carrier.phone}</Row>
            )}
            <Row label="Carrier total">{money(m.carrier.total)}</Row>
          </>
        )}
        <div className="my-1 border-t border-slate-200" />
        <Row label="Loaded / empty miles">
          {load.loaded_miles} / {load.empty_miles}
        </Row>
        {load.driver_miles != null && (
          <Row label="Driver miles">{load.driver_miles}</Row>
        )}
        {load.dispatcher && (
          <Row label="Dispatcher">{load.dispatcher.name}</Row>
        )}
      </Box>

      <Box title="Notes" className="lg:col-span-2">
        {(
          [
            ['Dispatch (carrier & driver see)', load.dispatch_notes],
            ['Customer (on invoice)', load.customer_notes],
            ['Internal', load.internal_notes],
          ] as const
        ).map(([label, text]) => (
          <div key={label} className="mb-2 text-sm">
            <p className="text-xs text-slate-500">{label}</p>
            <p className="whitespace-pre-wrap">{text || '—'}</p>
          </div>
        ))}
      </Box>
    </div>
  )
}

// ---- Files ------------------------------------------------------------------------------------

const CATEGORIES: [FileCategory, string][] = [
  ['pod', 'Proof of delivery (POD)'],
  ['bol', 'Signed BOL'],
  ['ratecon', 'Signed rate confirmation'],
  ['other', 'Other'],
]

function FilesTab({ load }: { load: Load }) {
  const queryClient = useQueryClient()
  const role = useMe().data!.role
  const key = ['files', 'load', load.id]
  const files = useQuery({
    queryKey: key,
    queryFn: () => listFiles('load', load.id),
  })
  const [category, setCategory] = useState<FileCategory>('pod')
  const [over, setOver] = useState(false)

  const upload = useMutation({
    mutationFn: (file: File) => uploadFile('load', load.id, category, file),
    onSuccess: (f) => {
      queryClient.invalidateQueries({ queryKey: key })
      queryClient.invalidateQueries({ queryKey: ['load-events', load.id] })
      toast(`${f.original_name} uploaded.`)
    },
    onError: (e) => toast(e.message, 'error'),
  })
  const remove = useMutation({
    mutationFn: deleteFile,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
    onError: (e) => toast(e.message, 'error'),
  })
  const open = (id: string) =>
    fileUrl(id).then(
      ({ url }) => window.open(url, '_blank', 'noopener'),
      (e: Error) => toast(e.message, 'error'),
    )

  function drop(e: DragEvent) {
    e.preventDefault()
    setOver(false)
    Array.from(e.dataTransfer.files).forEach((f) => upload.mutate(f))
  }

  return (
    <div className="space-y-4">
      <div
        onDragOver={(e) => {
          e.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={drop}
        className={`flex flex-col items-center gap-3 rounded-lg border-2 border-dashed p-8 text-center text-sm ${
          over ? 'border-teal-500 bg-teal-50' : 'border-slate-300'
        }`}
      >
        <FileUp className="text-slate-400" />
        <p className="text-slate-600">
          Drop PDF, JPG or PNG files here (up to 10 MB each), or
        </p>
        <div className="flex items-center gap-2">
          <select
            aria-label="Category"
            className="input w-56"
            value={category}
            onChange={(e) => setCategory(e.target.value as FileCategory)}
          >
            {CATEGORIES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
          <label className="btn btn-primary cursor-pointer">
            {upload.isPending ? 'Uploading…' : 'Choose files'}
            <input
              type="file"
              multiple
              accept="application/pdf,image/png,image/jpeg"
              className="sr-only"
              onChange={(e) => {
                Array.from(e.target.files ?? []).forEach((f) =>
                  upload.mutate(f),
                )
                e.target.value = ''
              }}
            />
          </label>
        </div>
      </div>

      <QueryState
        query={files}
        isEmpty={(d) => d.length === 0}
        empty="No files uploaded yet."
      >
        {(data) => (
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
            {data.map((f) => (
              <li
                key={f.id}
                className="flex items-center gap-3 px-3 py-2 text-sm"
              >
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs font-semibold text-slate-600 uppercase">
                  {f.category}
                </span>
                <button
                  className="flex-1 truncate text-left text-teal-700 hover:underline"
                  onClick={() => open(f.id)}
                >
                  {f.original_name}
                </button>
                <span className="text-xs text-slate-500">
                  {(f.size_bytes / 1024).toFixed(0)} KB ·{' '}
                  {fmtDateTime(f.created_at)}
                </span>
                {role !== 'accounting' && (
                  <button
                    className="text-slate-400 hover:text-red-700"
                    aria-label={`Delete ${f.original_name}`}
                    onClick={() =>
                      confirm(`Delete ${f.original_name}?`) &&
                      remove.mutate(f.id)
                    }
                  >
                    <Trash2 size={15} />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </QueryState>
    </div>
  )
}

// ---- History ----------------------------------------------------------------------------------

function eventText(e: LoadEvent) {
  switch (e.event_type) {
    case 'status_change':
      return e.from_status
        ? `${STATUS[e.from_status].label} → ${e.to_status ? STATUS[e.to_status].label : ''}`
        : `Created as ${e.to_status ? STATUS[e.to_status].label : ''}`
    case 'check_call':
      return `Check call${e.city || e.state ? `: ${[e.city, e.state].filter(Boolean).join(', ')}` : ''}`
    case 'email_sent':
      return 'Email sent'
    case 'document_generated':
      return 'Document generated'
    default:
      return 'Note'
  }
}

const DOT: Record<LoadEvent['event_type'], string> = {
  status_change: 'bg-navy-700',
  check_call: 'bg-teal-500',
  email_sent: 'bg-sky-500',
  document_generated: 'bg-slate-400',
  note: 'bg-amber-400',
}

function HistoryTab({ load, canAdd }: { load: Load; canAdd: boolean }) {
  const queryClient = useQueryClient()
  const events = useQuery({
    queryKey: ['load-events', load.id],
    queryFn: () => listEvents(load.id),
  })
  const [city, setCity] = useState('')
  const [state, setState] = useState('')
  const [note, setNote] = useState('')
  const [late, setLate] = useState(false)
  const add = useMutation({
    mutationFn: () =>
      addCheckCall(load.id, { city, state, note, is_late: late }),
    onSuccess: () => {
      setCity('')
      setState('')
      setNote('')
      setLate(false)
      queryClient.invalidateQueries({ queryKey: ['load-events', load.id] })
      queryClient.invalidateQueries({ queryKey: ['loads'] })
      toast('Check call added.')
    },
    onError: (e) => toast(e.message, 'error'),
  })
  function submit(e: FormEvent) {
    e.preventDefault()
    add.mutate()
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
      <QueryState
        query={events}
        isEmpty={(d) => d.length === 0}
        empty="No history yet."
      >
        {(data) => (
          <ol className="relative space-y-4 border-l border-slate-200 pl-5">
            {data.map((e) => (
              <li key={e.id} className="relative">
                <span
                  className={`absolute top-1.5 -left-[25px] size-2.5 rounded-full ring-4 ring-white ${DOT[e.event_type]}`}
                />
                <p className="text-sm font-medium text-slate-900">
                  {eventText(e)}
                  {e.is_late && (
                    <span className="ml-2 inline-flex items-center gap-1 rounded bg-red-50 px-1.5 text-xs font-semibold text-red-700">
                      <AlertTriangle size={11} /> Late
                    </span>
                  )}
                </p>
                {e.note && (
                  <p className="text-sm whitespace-pre-wrap text-slate-600">
                    {e.note}
                  </p>
                )}
                <p className="text-xs text-slate-500">
                  {fmtDateTime(e.created_at)}
                  {e.user_name && ` · ${e.user_name}`}
                </p>
              </li>
            ))}
          </ol>
        )}
      </QueryState>

      {canAdd && (
        <form
          onSubmit={submit}
          className="h-fit space-y-3 rounded-lg border border-slate-200 p-4"
        >
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <MessageSquarePlus size={16} /> Add check call
          </h2>
          <div className="grid grid-cols-[1fr_5rem] gap-2">
            <input
              className="input"
              placeholder="City"
              aria-label="City"
              value={city}
              onChange={(e) => setCity(e.target.value)}
            />
            <input
              className="input"
              placeholder="State"
              aria-label="State"
              value={state}
              maxLength={50}
              onChange={(e) => setState(e.target.value)}
            />
          </div>
          <textarea
            className="input min-h-20"
            placeholder="Note"
            aria-label="Note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={late}
              onChange={(e) => setLate(e.target.checked)}
            />{' '}
            Running late
          </label>
          <button
            className="btn btn-primary w-full"
            disabled={add.isPending || (!city && !note)}
          >
            {add.isPending ? 'Saving…' : 'Add check call'}
          </button>
        </form>
      )}
    </div>
  )
}

// ---- Driver pay adjustments ----------------------------------------------------------------------

const KIND_LABEL: Record<Adjustment['kind'], string> = {
  addition: 'Addition',
  deduction: 'Deduction',
  reimbursement: 'Reimbursement',
}

function PayTab({ load, onChange }: { load: Load; onChange: () => void }) {
  const [kind, setKind] = useState<Adjustment['kind']>('deduction')
  const [description, setDescription] = useState('')
  const [amount, setAmount] = useState<number | null>(null)
  const settled = !!load.driver_settlement_id
  const add = useMutation({
    mutationFn: () =>
      addAdjustment(load.id, { kind, description, amount_cents: amount ?? 0 }),
    onSuccess: () => {
      setDescription('')
      setAmount(null)
      onChange()
    },
    onError: (e) => toast(e.message, 'error'),
  })
  const remove = useMutation({
    mutationFn: (id: string) => deleteAdjustment(load.id, id),
    onSuccess: onChange,
    onError: (e) => toast(e.message, 'error'),
  })
  const sign = (k: Adjustment['kind']) => (k === 'deduction' ? -1 : 1)
  const net =
    load.money.driver_pay_cents +
    load.pay_adjustments.reduce((s, a) => s + sign(a.kind) * a.amount_cents, 0)

  return (
    <div className="max-w-2xl space-y-4">
      {settled && (
        <p className="alert-error">
          This load is in a driver settlement. Reverse it to change adjustments.
        </p>
      )}
      <div className="rounded-lg border border-slate-200">
        <div className="flex justify-between border-b border-slate-100 px-3 py-2 text-sm">
          <span>Standard pay</span>
          <span className="tabular-nums">
            {money(load.money.driver_pay_cents)}
          </span>
        </div>
        {load.pay_adjustments.map((a) => (
          <div
            key={a.id}
            className="flex items-center justify-between border-b border-slate-100 px-3 py-2 text-sm"
          >
            <span>
              {a.description}{' '}
              <span className="text-xs text-slate-500">
                ({KIND_LABEL[a.kind]})
              </span>
            </span>
            <span className="flex items-center gap-3 tabular-nums">
              {sign(a.kind) < 0 ? '−' : '+'}
              {money(a.amount_cents)}
              {!settled && (
                <button
                  className="text-slate-400 hover:text-red-700"
                  aria-label="Remove"
                  onClick={() => remove.mutate(a.id)}
                >
                  <Trash2 size={14} />
                </button>
              )}
            </span>
          </div>
        ))}
        <div className="flex justify-between px-3 py-2 text-sm font-semibold">
          <span>Net for this load</span>
          <span className="tabular-nums">{money(net)}</span>
        </div>
      </div>
      {!settled && (
        <div className="grid grid-cols-[9rem_1fr_8rem_auto] items-end gap-2">
          <select
            aria-label="Kind"
            className="input"
            value={kind}
            onChange={(e) => setKind(e.target.value as Adjustment['kind'])}
          >
            {Object.entries(KIND_LABEL).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
          <input
            aria-label="Description"
            className="input"
            placeholder="e.g. Fuel advance, Tolls, Unloading"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <MoneyInput ariaLabel="Amount" value={amount} onChange={setAmount} />
          <button
            className="btn"
            disabled={!description || !amount || add.isPending}
            onClick={() => add.mutate()}
          >
            Add
          </button>
        </div>
      )}
    </div>
  )
}
