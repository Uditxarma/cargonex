import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Ban,
  MapPin,
  Plus,
  Route as RouteIcon,
  Trash2,
} from 'lucide-react'
import {
  type FormEvent,
  type ReactNode,
  useEffect,
  useMemo,
  useState,
} from 'react'
import {
  useBlocker,
  useNavigate,
  useParams,
  useSearchParams,
} from 'react-router-dom'
import { ApiError } from '../../api/client'
import { type Driver, getItem, type ListName } from '../../api/lists'
import {
  assignmentWarnings,
  calculateMiles,
  type ChargeIn,
  createLoad,
  getLoad,
  type Load,
  type LoadIn,
  type StopIn,
  updateLoad,
} from '../../api/loads'
import { getSettings } from '../../api/settings'
import { useAccess } from '../../auth/useMe'
import { EntityPicker } from '../../components/EntityPicker'
import {
  Field,
  MoneyInput,
  PageHeader,
  QueryState,
  StatusBadge,
} from '../../components/ui'
import {
  driverStandardPay,
  type FscType,
  margin,
  money,
  PAY_TYPE_LABEL,
  type PayType,
  percent,
  type RateType,
  sideTotal,
} from '../../lib/money'
import { toast } from '../../lib/toast'
import { ListItemDrawer } from '../lists/ListItemDrawer'

// Client-side keys so React can track stops and charges while they are reordered.
type Keyed<T> = T & { key: string }
type Form = Omit<LoadIn, 'stops' | 'charges'> & {
  stops: Keyed<StopIn>[]
  charges: Keyed<ChargeIn>[]
}

let nextKey = 0
const key = () => `k${nextKey++}`

const EQUIPMENT = [
  'Dry Van',
  'Reefer',
  'Flatbed',
  'Step Deck',
  'Power Only',
  'Box Truck',
]

const blankStop = (stop_type: StopIn['stop_type']): Keyed<StopIn> => ({
  key: key(),
  stop_type,
  location_id: '',
  date: null,
  time_from: null,
  time_to: null,
  reference_numbers: null,
  commodity: null,
  pieces: null,
  weight_lbs: null,
  notes: null,
})

const EMPTY: Form = {
  customer_id: '',
  customer_ref: null,
  equipment_type: null,
  freight_terms: 'prepaid',
  cust_rate_type: 'flat',
  cust_rate_cents: 0,
  cust_pd_cents: 0,
  cust_fsc_type: 'flat',
  cust_fsc_value: 0,
  assignment_type: 'none',
  driver_id: null,
  truck_id: null,
  trailer_id: null,
  driver_pay_type: null,
  driver_pay_rate: null,
  driver_miles: null,
  driver_hours: null,
  carrier_id: null,
  carr_rate_type: 'flat',
  carr_rate_cents: 0,
  carr_pd_cents: 0,
  carr_fsc_type: 'flat',
  carr_fsc_value: 0,
  loaded_miles: 0,
  empty_miles: 0,
  dispatch_notes: null,
  customer_notes: null,
  internal_notes: null,
  stops: [],
  charges: [],
}

function fromLoad(load: Load): Form {
  const { stops, charges } = load
  const base = Object.fromEntries(
    Object.keys(EMPTY).map((k) => [k, load[k as keyof Load]]),
  ) as unknown as Form
  return {
    ...base,
    stops: stops.map((s) => ({
      key: key(),
      stop_type: s.stop_type,
      location_id: s.location_id,
      date: s.date,
      time_from: s.time_from?.slice(0, 5) ?? null,
      time_to: s.time_to?.slice(0, 5) ?? null,
      reference_numbers: s.reference_numbers,
      commodity: s.commodity,
      pieces: s.pieces,
      weight_lbs: s.weight_lbs,
      notes: s.notes,
    })),
    charges: charges.map((c) => ({
      key: key(),
      side: c.side,
      description: c.description,
      amount_cents: c.amount_cents,
    })),
  }
}

const toBody = (f: Form): LoadIn => ({
  ...f,
  stops: f.stops.map(({ key, ...s }) => s),
  charges: f.charges.map(({ key, ...c }) => c),
})

export function LoadFormPage() {
  const { id } = useParams()
  const existing = useQuery({
    queryKey: ['load', id],
    queryFn: () => getLoad(id!),
    enabled: !!id,
  })
  const [params] = useSearchParams()

  if (!id) return <LoadForm pending={params.get('pending') === '1'} />
  return (
    <QueryState query={existing}>
      {(load) => (
        <LoadForm
          key={load.version}
          load={load}
          pending={load.status === 'pending'}
        />
      )}
    </QueryState>
  )
}

function LoadForm({ load, pending }: { load?: Load; pending: boolean }) {
  // Dispatchers add locations only; customers and carriers come from the admin.
  const isAdmin = useAccess().role === 'admin'
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const initial = useMemo(
    () =>
      load
        ? fromLoad(load)
        : {
            ...EMPTY,
            stops: pending ? [] : [blankStop('pickup'), blankStop('delivery')],
          },
    [load, pending],
  )
  const [form, setForm] = useState<Form>(initial)
  const [dirty, setDirty] = useState(false)
  const [adding, setAdding] = useState<{
    list: ListName
    name: string
    onSaved: (id: string) => void
  } | null>(null)
  const settings = useQuery({ queryKey: ['settings'], queryFn: getSettings })

  const set = (patch: Partial<Form>) => {
    setForm((f) => ({ ...f, ...patch }))
    setDirty(true)
  }

  // --- Live money -------------------------------------------------------------------------
  const other = (side: ChargeIn['side']) =>
    form.charges
      .filter((c) => c.side === side)
      .reduce((s, c) => s + c.amount_cents, 0)
  const customer = sideTotal(
    form.cust_rate_type,
    form.cust_rate_cents,
    form.loaded_miles,
    form.cust_pd_cents,
    form.cust_fsc_type,
    form.cust_fsc_value,
    other('customer'),
  )
  const carrier = sideTotal(
    form.carr_rate_type,
    form.carr_rate_cents,
    form.loaded_miles,
    form.carr_pd_cents,
    form.carr_fsc_type,
    form.carr_fsc_value,
    other('carrier'),
  )
  const driver = useQuery({
    queryKey: ['drivers', 'one', form.driver_id],
    queryFn: () => getItem('drivers', form.driver_id!),
    enabled: !!form.driver_id,
  })
  const payType: PayType | null =
    form.driver_pay_type ?? driver.data?.default_pay_type ?? null
  const payRate =
    form.driver_pay_type && form.driver_pay_rate != null
      ? form.driver_pay_rate
      : (driver.data?.default_pay_rate ?? 0)
  const driverPay = payType
    ? driverStandardPay(
        payType,
        payRate,
        customer,
        {
          driver: form.driver_miles,
          loaded: form.loaded_miles,
          empty: form.empty_miles,
        },
        form.driver_hours ? Number(form.driver_hours) : null,
      )
    : 0
  const cost =
    form.assignment_type === 'carrier'
      ? carrier.total
      : form.assignment_type === 'driver'
        ? driverPay
        : 0
  const m = margin(customer.total, cost)

  // --- Warnings for the current selection ---------------------------------------------------
  const selection = {
    driver_id: form.assignment_type === 'driver' ? form.driver_id : null,
    truck_id: form.assignment_type === 'driver' ? form.truck_id : null,
    trailer_id: form.assignment_type === 'driver' ? form.trailer_id : null,
    carrier_id: form.assignment_type === 'carrier' ? form.carrier_id : null,
    load_id: load?.id ?? null,
  }
  const warnings = useQuery({
    queryKey: ['load-warnings', selection],
    queryFn: () => assignmentWarnings(selection),
    enabled: Object.values(selection).some(Boolean),
  })

  // --- Save -------------------------------------------------------------------------------
  const [openDocs, setOpenDocs] = useState(false)
  const save = useMutation({
    mutationFn: () =>
      load
        ? updateLoad(load.id, { ...toBody(form), version: load.version })
        : createLoad(toBody(form), pending),
    onSuccess: (saved) => {
      setDirty(false)
      queryClient.invalidateQueries({ queryKey: ['loads'] })
      queryClient.setQueryData(['load', saved.id], saved)
      toast(
        saved.load_number
          ? `Load #${saved.load_number} saved.`
          : 'Pending load saved (no number until it is opened).',
      )
      // navigate after the blocker sees dirty=false
      setTimeout(() =>
        navigate(`/loads/${saved.id}${openDocs ? '?tab=documents' : ''}`, {
          replace: !load,
        }),
      )
    },
  })
  const fieldErrors =
    save.error instanceof ApiError ? save.error.fieldErrors : {}
  const stale =
    save.error instanceof ApiError &&
    save.error.message.includes('someone else')

  const blocker = useBlocker(dirty && !save.isPending)
  useEffect(() => {
    if (blocker.state === 'blocked') {
      if (
        window.confirm(
          'You have unsaved changes. Leave this page and lose them?',
        )
      )
        blocker.proceed()
      else blocker.reset()
    }
  }, [blocker])
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  function submit(e: FormEvent) {
    e.preventDefault()
    save.mutate()
  }

  const locked = load?.locked_reason
  const blocked = warnings.data?.some((w) => w.level === 'block')
  const title = load
    ? load.load_number
      ? `Edit load #${load.load_number}`
      : 'Edit pending load'
    : pending
      ? 'New pending load'
      : 'New load'

  // --- Stops helpers ------------------------------------------------------------------------
  const setStop = (i: number, patch: Partial<StopIn>) =>
    set({ stops: form.stops.map((s, j) => (j === i ? { ...s, ...patch } : s)) })
  const moveStop = (i: number, by: -1 | 1) => {
    const stops = [...form.stops]
    ;[stops[i], stops[i + by]] = [stops[i + by], stops[i]]
    set({ stops })
  }

  return (
    <form onSubmit={submit} className="pb-20">
      <PageHeader
        title={
          <span className="flex items-center gap-3">
            {title} {load && <StatusBadge status={load.status} />}
          </span>
        }
        subtitle={
          pending && !load
            ? 'A quote or phone call that is not confirmed yet. Only the customer, rate and equipment are needed; it gets a number when you open it.'
            : undefined
        }
      />

      {locked && <p className="alert-error mb-4">{locked}</p>}
      {save.error && (
        <div
          role="alert"
          className="alert-error mb-4 flex items-center justify-between gap-3"
        >
          <div>
            {save.error.message}
            {Object.keys(fieldErrors).length > 0 && (
              <ul className="mt-1 list-disc pl-5 text-xs">
                {Object.entries(fieldErrors).map(([k, v]) => (
                  <li key={k}>
                    {k.replaceAll('_', ' ').replaceAll('.', ' › ')}: {v}
                  </li>
                ))}
              </ul>
            )}
          </div>
          {stale && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setDirty(false)
                queryClient.invalidateQueries({ queryKey: ['load', load?.id] })
              }}
            >
              Reload
            </button>
          )}
        </div>
      )}

      <fieldset disabled={!!locked} className="space-y-5">
        {/* ---------------- Load info ---------------- */}
        <Card title="Load info">
          <div className="grid grid-cols-4 gap-3">
            <Field
              label="Customer"
              className="col-span-2"
              error={fieldErrors.customer_id}
            >
              <EntityPicker
                list="customers"
                ariaLabel="Customer"
                value={form.customer_id || null}
                onChange={(id) => set({ customer_id: id ?? '' })}
                onAddNew={
                  !isAdmin
                    ? undefined
                    : (name) =>
                        setAdding({
                          list: 'customers',
                          name,
                          onSaved: (id) => set({ customer_id: id }),
                        })
                }
              />
            </Field>
            <Field label="Customer reference">
              <input
                className="input"
                value={form.customer_ref ?? ''}
                onChange={(e) => set({ customer_ref: e.target.value })}
                placeholder="PO or load #"
              />
            </Field>
            <Field label="Equipment">
              <input
                className="input"
                list="equipment"
                value={form.equipment_type ?? ''}
                onChange={(e) => set({ equipment_type: e.target.value })}
              />
              <datalist id="equipment">
                {EQUIPMENT.map((e) => (
                  <option key={e} value={e} />
                ))}
              </datalist>
            </Field>
            <Field label="Freight terms (BOL)">
              <select
                className="input"
                value={form.freight_terms}
                onChange={(e) =>
                  set({
                    freight_terms: e.target.value as Form['freight_terms'],
                  })
                }
              >
                <option value="prepaid">Prepaid</option>
                <option value="collect">Collect</option>
                <option value="third_party">Third party</option>
              </select>
            </Field>
            {load?.dispatcher && (
              <Field label="Dispatcher">
                <input
                  className="input"
                  value={load.dispatcher.name}
                  disabled
                />
              </Field>
            )}
          </div>
        </Card>

        {/* ---------------- Customer rate ---------------- */}
        <Card
          title="Customer rate"
          aside={<Total label="Customer total" cents={customer.total} />}
        >
          <RateBlock
            prefix="cust"
            form={form}
            set={set}
            miles={form.loaded_miles}
            total={customer}
          />
          <Charges side="customer" form={form} set={set} />
        </Card>

        {/* ---------------- Assignment ---------------- */}
        <Card
          title="Assignment"
          aside={
            <div className="text-right text-sm">
              <div className="text-xs text-slate-500 uppercase">Margin</div>
              <div
                className={`text-lg font-semibold tabular-nums ${m.cents < 0 ? 'text-red-700' : 'text-slate-900'}`}
              >
                {money(m.cents)}{' '}
                <span className="text-sm text-slate-500">{percent(m.bp)}</span>
              </div>
            </div>
          }
        >
          <div
            className="mb-4 inline-flex rounded-md border border-slate-300 p-0.5"
            role="radiogroup"
          >
            {(['none', 'driver', 'carrier'] as const).map((t) => (
              <button
                key={t}
                type="button"
                role="radio"
                aria-checked={form.assignment_type === t}
                onClick={() => set({ assignment_type: t })}
                className={`rounded px-3 py-1 text-sm font-medium ${
                  form.assignment_type === t
                    ? 'bg-navy-900 text-white'
                    : 'text-slate-600 hover:bg-slate-100'
                }`}
              >
                {
                  {
                    none: 'Not assigned',
                    driver: 'Company driver',
                    carrier: 'Carrier',
                  }[t]
                }
              </button>
            ))}
          </div>

          {warnings.data && warnings.data.length > 0 && (
            <div
              role="alert"
              className={`mb-4 rounded-md border px-3 py-2 text-sm ${
                blocked
                  ? 'border-red-300 bg-red-50 text-red-900'
                  : 'border-amber-300 bg-amber-50 text-amber-900'
              }`}
            >
              {warnings.data.map((w) => (
                <p key={w.message} className="flex items-start gap-2">
                  {w.level === 'block' ? (
                    <Ban size={15} className="mt-0.5 shrink-0" />
                  ) : (
                    <AlertTriangle size={15} className="mt-0.5 shrink-0" />
                  )}
                  {w.message}
                </p>
              ))}
            </div>
          )}

          {form.assignment_type === 'driver' && (
            <DriverBlock
              form={form}
              set={set}
              driver={driver.data}
              driverPay={driverPay}
              payType={payType}
            />
          )}
          {form.assignment_type === 'carrier' && (
            <>
              <div className="mb-4 grid grid-cols-4 gap-3">
                <Field label="Carrier" className="col-span-2">
                  <EntityPicker
                    list="carriers"
                    ariaLabel="Carrier"
                    value={form.carrier_id}
                    onChange={(id) => set({ carrier_id: id })}
                    onAddNew={
                      !isAdmin
                        ? undefined
                        : (name) =>
                            setAdding({
                              list: 'carriers',
                              name,
                              onSaved: (id) => set({ carrier_id: id }),
                            })
                    }
                  />
                </Field>
                <div className="col-span-2 self-end text-right">
                  <Total label="Carrier cost" cents={carrier.total} />
                </div>
              </div>
              <RateBlock
                prefix="carr"
                form={form}
                set={set}
                miles={form.loaded_miles}
                total={carrier}
              />
              <Charges side="carrier" form={form} set={set} />
            </>
          )}
          {form.assignment_type === 'none' && (
            <p className="text-sm text-slate-500">
              Assign a driver and truck, or a carrier, before dispatching.
            </p>
          )}
        </Card>

        {/* ---------------- Stops ---------------- */}
        <Card
          title="Stops"
          aside={
            <div className="flex gap-2">
              <button
                type="button"
                className="btn"
                onClick={() =>
                  set({ stops: [...form.stops, blankStop('pickup')] })
                }
              >
                <Plus size={15} /> Pickup
              </button>
              <button
                type="button"
                className="btn"
                onClick={() =>
                  set({ stops: [...form.stops, blankStop('delivery')] })
                }
              >
                <Plus size={15} /> Delivery
              </button>
            </div>
          }
        >
          {form.stops.length === 0 && (
            <p className="text-sm text-slate-500">
              {pending
                ? 'Stops are optional for a pending load.'
                : 'Add at least one pickup and one delivery.'}
            </p>
          )}
          <ol className="space-y-3">
            {form.stops.map((stop, i) => (
              <StopCard
                key={stop.key}
                stop={stop}
                index={i}
                count={form.stops.length}
                onChange={(patch) => setStop(i, patch)}
                onMove={(by) => moveStop(i, by)}
                onRemove={() =>
                  set({ stops: form.stops.filter((_, j) => j !== i) })
                }
                onAddLocation={(name) =>
                  setAdding({
                    list: 'locations',
                    name,
                    onSaved: (id) => setStop(i, { location_id: id }),
                  })
                }
              />
            ))}
          </ol>
        </Card>

        {/* ---------------- Miles ---------------- */}
        <Card
          title="Miles"
          aside={
            settings.data?.maps_enabled && (
              <CalculateMiles
                locationIds={form.stops
                  .map((s) => s.location_id)
                  .filter(Boolean)}
                onMiles={(miles) => set({ loaded_miles: miles })}
              />
            )
          }
        >
          <div className="grid grid-cols-4 gap-3">
            <NumberField
              label="Loaded miles"
              value={form.loaded_miles}
              onChange={(v) => set({ loaded_miles: v ?? 0 })}
            />
            <NumberField
              label="Empty miles"
              value={form.empty_miles}
              onChange={(v) => set({ empty_miles: v ?? 0 })}
            />
            <NumberField
              label="Driver miles"
              hint="Blank = loaded + empty"
              value={form.driver_miles}
              onChange={(v) => set({ driver_miles: v })}
            />
            <Field label="Driver hours">
              <input
                className="input"
                inputMode="decimal"
                value={form.driver_hours ?? ''}
                onChange={(e) => set({ driver_hours: e.target.value || null })}
              />
            </Field>
          </div>
        </Card>

        {/* ---------------- Notes ---------------- */}
        <Card title="Notes">
          <div className="grid grid-cols-3 gap-3">
            {(
              [
                [
                  'dispatch_notes',
                  'Dispatch notes',
                  'Printed for the carrier and driver',
                ],
                ['customer_notes', 'Customer notes', 'Printed on the invoice'],
                [
                  'internal_notes',
                  'Internal notes',
                  'Staff only, never printed',
                ],
              ] as const
            ).map(([k, label, hint]) => (
              <Field key={k} label={label} hint={hint}>
                <textarea
                  className="input min-h-24"
                  value={form[k] ?? ''}
                  onChange={(e) => set({ [k]: e.target.value })}
                />
              </Field>
            ))}
          </div>
        </Card>
      </fieldset>

      <div className="fixed right-0 bottom-0 left-56 z-10 flex items-center gap-2 border-t border-slate-200 bg-white/95 px-6 py-3 backdrop-blur">
        <button
          type="submit"
          className="btn btn-primary"
          disabled={save.isPending || !!locked || blocked}
          onClick={() => setOpenDocs(false)}
        >
          {save.isPending ? 'Saving…' : 'Save'}
        </button>
        <button
          type="submit"
          className="btn"
          disabled={save.isPending || !!locked || blocked}
          onClick={() => setOpenDocs(true)}
        >
          Save & open documents
        </button>
        <button type="button" className="btn" onClick={() => navigate(-1)}>
          Cancel
        </button>
        <span className="ml-auto text-sm text-slate-500">
          Customer {money(customer.total)} · Cost {money(cost)} ·{' '}
          <strong className={m.cents < 0 ? 'text-red-700' : 'text-slate-900'}>
            Margin {money(m.cents)} ({percent(m.bp)})
          </strong>
        </span>
      </div>

      {adding && (
        <ListItemDrawer
          list={adding.list}
          open
          item={null}
          prefill={{ name: adding.name }}
          onClose={() => setAdding(null)}
          onSaved={(saved) => adding.onSaved(saved.id)}
        />
      )}
    </form>
  )
}

// ---- Pieces ---------------------------------------------------------------------------------

function Card({
  title,
  aside,
  children,
}: {
  title: string
  aside?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="rounded-lg border border-slate-200 p-4">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold tracking-wide text-slate-900 uppercase">
          {title}
        </h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

function Total({ label, cents }: { label: string; cents: number }) {
  return (
    <div className="text-right">
      <div className="text-xs text-slate-500 uppercase">{label}</div>
      <div className="text-lg font-semibold text-slate-900 tabular-nums">
        {money(cents)}
      </div>
    </div>
  )
}

function NumberField({
  label,
  value,
  onChange,
  hint,
}: {
  label: string
  value: number | null
  onChange: (v: number | null) => void
  hint?: string
}) {
  return (
    <Field label={label} hint={hint}>
      <input
        className="input"
        type="number"
        min={0}
        value={value ?? ''}
        onChange={(e) =>
          onChange(
            e.target.value === ''
              ? null
              : Math.max(0, Math.round(Number(e.target.value))),
          )
        }
      />
    </Field>
  )
}

function RateBlock({
  prefix,
  form,
  set,
  miles,
  total,
}: {
  prefix: 'cust' | 'carr'
  form: Form
  set: (p: Partial<Form>) => void
  miles: number
  total: ReturnType<typeof sideTotal>
}) {
  const k = <S extends string>(s: S) =>
    `${prefix}_${s}` as `cust_${S}` | `carr_${S}`
  const rateType = form[k('rate_type')] as RateType
  const fscType = form[k('fsc_type')] as FscType
  return (
    <div className="grid grid-cols-6 items-end gap-3">
      <Field label="Rate type">
        <select
          className="input"
          value={rateType}
          onChange={(e) => set({ [k('rate_type')]: e.target.value })}
        >
          <option value="flat">Flat</option>
          <option value="per_mile">Per mile</option>
        </select>
      </Field>
      <Field
        label={
          rateType === 'per_mile'
            ? `Rate per mile (× ${miles} mi)`
            : 'Line haul'
        }
      >
        <MoneyInput
          value={form[k('rate_cents')] as number}
          onChange={(c) => set({ [k('rate_cents')]: c ?? 0 })}
        />
      </Field>
      <Field label="Extra P/D">
        <MoneyInput
          value={form[k('pd_cents')] as number}
          onChange={(c) => set({ [k('pd_cents')]: c ?? 0 })}
        />
      </Field>
      <Field label="FSC">
        <div className="flex gap-1">
          <select
            aria-label="FSC type"
            className="input w-16 px-2"
            value={fscType}
            onChange={(e) =>
              set({ [k('fsc_type')]: e.target.value, [k('fsc_value')]: 0 })
            }
          >
            <option value="flat">AED</option>
            <option value="percent">%</option>
          </select>
          <MoneyInput
            ariaLabel="FSC value"
            prefix=""
            placeholder={fscType === 'percent' ? '18' : '0.00'}
            value={form[k('fsc_value')] as number}
            onChange={(c) => set({ [k('fsc_value')]: c ?? 0 })}
          />
        </div>
      </Field>
      <dl className="col-span-2 grid grid-cols-4 gap-1 rounded-md bg-slate-50 px-3 py-1.5 text-xs text-slate-600 tabular-nums">
        <dt>Line haul</dt>
        <dt>P/D</dt>
        <dt>FSC</dt>
        <dt>Other</dt>
        <dd>{money(total.line_haul)}</dd>
        <dd>{money(total.pd)}</dd>
        <dd>{money(total.fsc)}</dd>
        <dd>{money(total.other)}</dd>
      </dl>
    </div>
  )
}

function Charges({
  side,
  form,
  set,
}: {
  side: ChargeIn['side']
  form: Form
  set: (p: Partial<Form>) => void
}) {
  const rows = form.charges
    .map((c, i) => ({ c, i }))
    .filter(({ c }) => c.side === side)
  const update = (i: number, patch: Partial<ChargeIn>) =>
    set({
      charges: form.charges.map((c, j) => (j === i ? { ...c, ...patch } : c)),
    })
  return (
    <div className="mt-4">
      <div className="mb-1 flex items-center justify-between">
        <span className="text-xs font-medium text-slate-500 uppercase">
          Other {side} charges (lumper, detention…)
        </span>
        <button
          type="button"
          className="text-sm font-medium text-teal-700 hover:underline"
          onClick={() =>
            set({
              charges: [
                ...form.charges,
                { key: key(), side, description: '', amount_cents: 0 },
              ],
            })
          }
        >
          + Add charge
        </button>
      </div>
      {rows.map(({ c, i }) => (
        <div key={c.key} className="mb-2 grid grid-cols-[1fr_10rem_auto] gap-2">
          <input
            aria-label="Charge description"
            className="input"
            placeholder="Description"
            required
            value={c.description}
            onChange={(e) => update(i, { description: e.target.value })}
          />
          <MoneyInput
            ariaLabel="Charge amount"
            value={c.amount_cents}
            onChange={(v) => update(i, { amount_cents: v ?? 0 })}
          />
          <button
            type="button"
            className="btn px-2"
            aria-label="Remove charge"
            onClick={() =>
              set({ charges: form.charges.filter((_, j) => j !== i) })
            }
          >
            <Trash2 size={15} />
          </button>
        </div>
      ))}
    </div>
  )
}

function DriverBlock({
  form,
  set,
  driver,
  driverPay,
  payType,
}: {
  form: Form
  set: (p: Partial<Form>) => void
  driver: Driver | undefined
  driverPay: number
  payType: PayType | null
}) {
  const overriding = form.driver_pay_type !== null
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-3">
        <Field label="Driver" className="col-span-2">
          <EntityPicker
            list="drivers"
            ariaLabel="Driver"
            value={form.driver_id}
            onChange={(id) => set({ driver_id: id })}
          />
        </Field>
        <Field label="Truck">
          <EntityPicker
            list="trucks"
            ariaLabel="Truck"
            value={form.truck_id}
            onChange={(id) => set({ truck_id: id })}
          />
        </Field>
        <Field label="Trailer">
          <EntityPicker
            list="trailers"
            ariaLabel="Trailer"
            value={form.trailer_id}
            onChange={(id) => set({ trailer_id: id })}
          />
        </Field>
      </div>
      <div className="flex flex-wrap items-end gap-3 rounded-md bg-slate-50 p-3">
        <label className="flex items-center gap-2 pb-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={overriding}
            onChange={(e) =>
              set(
                e.target.checked
                  ? {
                      driver_pay_type: driver?.default_pay_type ?? 'per_mile',
                      driver_pay_rate: driver?.default_pay_rate ?? 0,
                    }
                  : { driver_pay_type: null, driver_pay_rate: null },
              )
            }
          />
          Override pay for this load
        </label>
        {overriding ? (
          <>
            <Field label="Pay type">
              <select
                className="input"
                value={form.driver_pay_type ?? 'per_mile'}
                onChange={(e) =>
                  set({ driver_pay_type: e.target.value as PayType })
                }
              >
                {Object.entries(PAY_TYPE_LABEL).map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            </Field>
            <Field
              label={form.driver_pay_type === 'percent' ? 'Percent' : 'Rate'}
            >
              <MoneyInput
                prefix={form.driver_pay_type === 'percent' ? '%' : 'AED'}
                value={form.driver_pay_rate}
                onChange={(c) => set({ driver_pay_rate: c ?? 0 })}
              />
            </Field>
          </>
        ) : (
          <p className="pb-2 text-sm text-slate-500">
            {driver
              ? `Using ${driver.name}'s default: ${PAY_TYPE_LABEL[driver.default_pay_type]}`
              : 'Pick a driver to use their default pay.'}
          </p>
        )}
        <div className="ml-auto">
          <Total
            label={`Driver pay${payType ? ` (${PAY_TYPE_LABEL[payType].toLowerCase()})` : ''}`}
            cents={driverPay}
          />
        </div>
      </div>
    </div>
  )
}

function StopCard({
  stop,
  index,
  count,
  onChange,
  onMove,
  onRemove,
  onAddLocation,
}: {
  stop: Keyed<StopIn>
  index: number
  count: number
  onChange: (patch: Partial<StopIn>) => void
  onMove: (by: -1 | 1) => void
  onRemove: () => void
  onAddLocation: (name: string) => void
}) {
  const text = (k: keyof StopIn) => ({
    value: (stop[k] as string | null) ?? '',
    onChange: (e: { target: { value: string } }) =>
      onChange({ [k]: e.target.value || null }),
  })
  const pickup = stop.stop_type === 'pickup'
  return (
    <li
      className={`rounded-md border-l-4 bg-white p-3 ring-1 ring-slate-200 ${pickup ? 'border-l-sky-500' : 'border-l-emerald-500'}`}
    >
      <div className="mb-2 flex items-center gap-2">
        <span className="flex size-6 items-center justify-center rounded-full bg-slate-100 text-xs font-semibold">
          {index + 1}
        </span>
        <select
          aria-label="Stop type"
          className="input w-32 py-1"
          value={stop.stop_type}
          onChange={(e) =>
            onChange({ stop_type: e.target.value as StopIn['stop_type'] })
          }
        >
          <option value="pickup">Pickup</option>
          <option value="delivery">Delivery</option>
        </select>
        <MapPin size={15} className="text-slate-400" />
        <div className="ml-auto flex gap-1">
          <button
            type="button"
            className="btn px-2"
            disabled={index === 0}
            onClick={() => onMove(-1)}
            aria-label="Move up"
          >
            <ArrowUp size={14} />
          </button>
          <button
            type="button"
            className="btn px-2"
            disabled={index === count - 1}
            onClick={() => onMove(1)}
            aria-label="Move down"
          >
            <ArrowDown size={14} />
          </button>
          <button
            type="button"
            className="btn px-2"
            onClick={onRemove}
            aria-label="Remove stop"
          >
            <Trash2 size={14} />
          </button>
        </div>
      </div>
      <div className="grid grid-cols-6 gap-3">
        <Field label="Location" className="col-span-3">
          <EntityPicker
            list="locations"
            ariaLabel={`Stop ${index + 1} location`}
            value={stop.location_id || null}
            onChange={(id) => onChange({ location_id: id ?? '' })}
            onAddNew={onAddLocation}
          />
        </Field>
        <Field label="Date">
          <input type="date" className="input" {...text('date')} />
        </Field>
        <Field label="From">
          <input type="time" className="input" {...text('time_from')} />
        </Field>
        <Field label="To">
          <input type="time" className="input" {...text('time_to')} />
        </Field>
        <Field label="Reference / PO numbers" className="col-span-2">
          <input className="input" {...text('reference_numbers')} />
        </Field>
        <Field label="Commodity" className="col-span-2">
          <input className="input" {...text('commodity')} />
        </Field>
        <Field label="Pieces">
          <input
            type="number"
            min={0}
            className="input"
            value={stop.pieces ?? ''}
            onChange={(e) =>
              onChange({
                pieces: e.target.value === '' ? null : Number(e.target.value),
              })
            }
          />
        </Field>
        <Field label="Weight (lbs)">
          <input
            type="number"
            min={0}
            className="input"
            value={stop.weight_lbs ?? ''}
            onChange={(e) =>
              onChange({
                weight_lbs:
                  e.target.value === '' ? null : Number(e.target.value),
              })
            }
          />
        </Field>
        <Field label="Stop notes" className="col-span-6">
          <input className="input" {...text('notes')} />
        </Field>
      </div>
    </li>
  )
}

function CalculateMiles({
  locationIds,
  onMiles,
}: {
  locationIds: string[]
  onMiles: (miles: number) => void
}) {
  const calc = useMutation({
    mutationFn: () => calculateMiles(locationIds),
    onSuccess: (r) => {
      onMiles(r.miles)
      toast(`Loaded miles set to ${r.miles}.`)
    },
    onError: (e) => toast(e.message, 'error'),
  })
  return (
    <button
      type="button"
      className="btn"
      disabled={locationIds.length < 2 || calc.isPending}
      onClick={() => calc.mutate()}
    >
      <RouteIcon size={15} />{' '}
      {calc.isPending ? 'Calculating…' : 'Calculate miles'}
    </button>
  )
}
